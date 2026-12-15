//! C-ABI Foreign Function Interface for `reservation_core`.
//!
//! Exposes an ultra-fast, zero-GC native interface that can be loaded dynamically
//! by Python (`ctypes` / `cffi`), C#, and C++ without external build script requirements.
//!
//! Every exported function is protected with `std::panic::catch_unwind` to prevent
//! unexpected internal panics from crossing the FFI boundary and aborting host processes.

use crate::interval::Interval;
use crate::table::{ReservationTable, RESERVATION_TABLE_MAGIC};
use crate::transaction::{
    ExecutionCommitmentLedger, ReservationTransaction, TransactionError,
    EXECUTION_COMMITMENT_LEDGER_MAGIC, RESERVATION_TRANSACTION_MAGIC,
};
use std::ffi::{CStr, CString};
use std::os::raw::c_char;

#[inline]
unsafe fn valid_table_ref<'a>(ptr: *const ReservationTable) -> Option<&'a ReservationTable> {
    if ptr.is_null() || !ptr.is_aligned() || ptr.cast::<u64>().read() != RESERVATION_TABLE_MAGIC {
        return None;
    }
    let table = &*ptr;
    table.is_valid_handle().then_some(table)
}

#[inline]
unsafe fn valid_table_mut<'a>(ptr: *mut ReservationTable) -> Option<&'a mut ReservationTable> {
    if ptr.is_null() || !ptr.is_aligned() || ptr.cast::<u64>().read() != RESERVATION_TABLE_MAGIC {
        return None;
    }
    let table = &mut *ptr;
    table.is_valid_handle().then_some(table)
}

#[inline]
unsafe fn valid_transaction_ref<'a>(
    ptr: *const ReservationTransaction,
) -> Option<&'a ReservationTransaction> {
    if ptr.is_null()
        || !ptr.is_aligned()
        || ptr.cast::<u64>().read() != RESERVATION_TRANSACTION_MAGIC
    {
        return None;
    }
    let transaction = &*ptr;
    transaction.is_valid_handle().then_some(transaction)
}

#[inline]
unsafe fn valid_transaction_mut<'a>(
    ptr: *mut ReservationTransaction,
) -> Option<&'a mut ReservationTransaction> {
    if ptr.is_null()
        || !ptr.is_aligned()
        || ptr.cast::<u64>().read() != RESERVATION_TRANSACTION_MAGIC
    {
        return None;
    }
    let transaction = &mut *ptr;
    transaction.is_valid_handle().then_some(transaction)
}

#[inline]
unsafe fn valid_ledger_ref<'a>(
    ptr: *const ExecutionCommitmentLedger,
) -> Option<&'a ExecutionCommitmentLedger> {
    if ptr.is_null()
        || !ptr.is_aligned()
        || ptr.cast::<u64>().read() != EXECUTION_COMMITMENT_LEDGER_MAGIC
    {
        return None;
    }
    let ledger = &*ptr;
    ledger.is_valid_handle().then_some(ledger)
}

#[inline]
unsafe fn valid_ledger_mut<'a>(
    ptr: *mut ExecutionCommitmentLedger,
) -> Option<&'a mut ExecutionCommitmentLedger> {
    if ptr.is_null()
        || !ptr.is_aligned()
        || ptr.cast::<u64>().read() != EXECUTION_COMMITMENT_LEDGER_MAGIC
    {
        return None;
    }
    let ledger = &mut *ptr;
    ledger.is_valid_handle().then_some(ledger)
}

macro_rules! ffi_guard {
    ($fallback:expr, $body:expr) => {
        match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| $body)) {
            Ok(v) => v,
            Err(_) => $fallback,
        }
    };
}

/// Helper to convert a C string to an `&str`.
#[inline(always)]
unsafe fn c_to_str<'a>(ptr: *const c_char) -> Option<&'a str> {
    if ptr.is_null() {
        None
    } else {
        CStr::from_ptr(ptr).to_str().ok()
    }
}

/// Helper to convert an optional C string to an `Option<&str>`.
#[inline(always)]
unsafe fn c_to_opt_str<'a>(ptr: *const c_char) -> Option<&'a str> {
    if ptr.is_null() {
        None
    } else {
        let s = CStr::from_ptr(ptr).to_str().ok()?;
        if s.is_empty() {
            None
        } else {
            Some(s)
        }
    }
}

/// Creates a new `ReservationTable` on the heap.
#[no_mangle]
pub extern "C" fn reservation_table_create() -> *mut ReservationTable {
    ffi_guard!(std::ptr::null_mut(), {
        Box::into_raw(Box::new(ReservationTable::new()))
    })
}

/// Destroys a `ReservationTable` created by [`reservation_table_create`].
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_destroy(tbl: *mut ReservationTable) {
    ffi_guard!((), {
        if valid_table_mut(tbl).is_some() {
            drop(Box::from_raw(tbl));
        }
    });
}

/// Clears all scheduled reservations.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_clear(tbl: *mut ReservationTable) {
    ffi_guard!((), {
        if let Some(table) = valid_table_mut(tbl) {
            table.clear();
        }
    });
}

/// Clears all reservations and pinned occupancy.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_reset_all(tbl: *mut ReservationTable) {
    ffi_guard!((), {
        if let Some(table) = valid_table_mut(tbl) {
            table.reset_all();
        }
    });
}

/// Inserts a node reservation `[start, end)`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_reserve_node(
    tbl: *mut ReservationTable,
    node: *const c_char,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let node_str = match c_to_str(node) {
            Some(s) => s,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };

        table.reserve_node(node_str, span, agv_str);
        true
    })
}

/// Inserts an edge reservation `[start, end)`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_reserve_edge(
    tbl: *mut ReservationTable,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };

        table.reserve_edge(src_str, dst_str, span, agv_str);
        true
    })
}

/// Checks whether a node is free over `[start, end)`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_is_node_free(
    tbl: *const ReservationTable,
    node: *const c_char,
    start: i64,
    end: i64,
    capacity: usize,
    exclude_agv: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return false,
        };
        let node_str = match c_to_str(node) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        let exclude = c_to_opt_str(exclude_agv);

        table.is_node_free(node_str, span, capacity, exclude)
    })
}

/// Checks whether an edge is free over `[start, end)`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_is_edge_free(
    tbl: *const ReservationTable,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    capacity: usize,
    exclude_agv: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return false,
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        let exclude = c_to_opt_str(exclude_agv);

        table.is_edge_free(src_str, dst_str, span, capacity, exclude)
    })
}

/// Checks whether opposing edge (dst -> src) is free over `[start, end)`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_is_opposing_edge_free(
    tbl: *const ReservationTable,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    exclude_agv: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return false,
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        let exclude = c_to_opt_str(exclude_agv);

        table.is_opposing_edge_free(src_str, dst_str, span, exclude)
    })
}

/// Releases one vehicle's reservation on a specific node.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_release_node(
    tbl: *mut ReservationTable,
    node: *const c_char,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let node_str = match c_to_str(node) {
            Some(s) => s,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };

        table.release_node(node_str, span, agv_str);
        true
    })
}

/// Releases one vehicle's reservation on a specific edge.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_release_edge(
    tbl: *mut ReservationTable,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };

        table.release_edge(src_str, dst_str, span, agv_str);
        true
    })
}

/// Releases all reservations belonging to `agv_id`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_release_all(
    tbl: *mut ReservationTable,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };

        table.release_all(agv_str);
        true
    })
}

/// Restores all reservations & pins in `dst` by cloning from `src`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_restore_from(
    dst: *mut ReservationTable,
    src: *const ReservationTable,
) -> bool {
    ffi_guard!(false, {
        if std::ptr::eq(dst, src) {
            return valid_table_ref(src).is_some();
        }
        let d = match valid_table_mut(dst) {
            Some(t) => t,
            None => return false,
        };
        let s = match valid_table_ref(src) {
            Some(t) => t,
            None => return false,
        };
        d.restore_from(s);
        true
    })
}

/// Creates a new `ReservationTable` on the heap cloned directly from `src`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_clone(
    src: *const ReservationTable,
) -> *mut ReservationTable {
    ffi_guard!(std::ptr::null_mut(), {
        match valid_table_ref(src) {
            Some(s) => Box::into_raw(Box::new(s.clone())),
            None => std::ptr::null_mut(),
        }
    })
}

/// Creates a cloned transaction handle.
///
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_transaction_clone(
    tx: *const ReservationTransaction,
) -> *mut ReservationTransaction {
    ffi_guard!(std::ptr::null_mut(), {
        match valid_transaction_ref(tx) {
            Some(transaction) => Box::into_raw(Box::new(transaction.clone())),
            None => std::ptr::null_mut(),
        }
    })
}

/// Applies newline-delimited node/edge reservation batch lines for `agv_id`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_reserve_batch(
    tbl: *mut ReservationTable,
    agv_id: *const c_char,
    script: *const c_char,
) -> usize {
    ffi_guard!(0, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return 0,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return 0,
        };
        let script_str = match c_to_str(script) {
            Some(s) => s,
            None => return 0,
        };
        table.reserve_batch_lines(agv_str, script_str)
    })
}

/// Purges reservations ending before `step`.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_purge_before(tbl: *mut ReservationTable, step: i64) {
    ffi_guard!((), {
        if let Some(table) = valid_table_mut(tbl) {
            table.purge_before(step);
        }
    });
}

/// Transfers physical pinned occupancy for an AGV.
/// `nodes_csv` and `edges_csv` are comma-separated strings (edges formatted as `src->dst,src2->dst2`).
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_transfer_pins(
    tbl: *mut ReservationTable,
    agv_id: *const c_char,
    nodes_csv: *const c_char,
    edges_csv: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        let agv_str = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };

        let mut nodes = Vec::new();
        if let Some(n_str) = c_to_opt_str(nodes_csv) {
            for n in n_str.split(',') {
                let tr = n.trim();
                if !tr.is_empty() {
                    nodes.push(tr.to_string());
                }
            }
        }

        let mut edges = Vec::new();
        if let Some(e_str) = c_to_opt_str(edges_csv) {
            for e in e_str.split(',') {
                let tr = e.trim();
                if let Some((s, d)) = tr.split_once("->") {
                    let st = s.trim();
                    let dt = d.trim();
                    if !st.is_empty() && !dt.is_empty() {
                        edges.push((st.to_string(), dt.to_string()));
                    }
                }
            }
        }

        table.transfer_pins(agv_str, &nodes, &edges);
        true
    })
}

/// Returns total number of reservations across nodes and edges.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_total_reservations(
    tbl: *const ReservationTable,
) -> usize {
    ffi_guard!(0, {
        match valid_table_ref(tbl) {
            Some(t) => t.total_reservations(),
            None => 0,
        }
    })
}

/// Computes utilization metric.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_utilization(
    tbl: *const ReservationTable,
    horizon: i64,
    n_nodes: usize,
    n_edges: usize,
) -> f64 {
    ffi_guard!(0.0, {
        match valid_table_ref(tbl) {
            Some(t) => t.utilization(horizon, n_nodes, n_edges),
            None => 0.0,
        }
    })
}

/// Returns conflicts on a node as a comma-separated C string.
/// Caller must free the returned string using [`reservation_table_free_string`].
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_node_conflicts_csv(
    tbl: *const ReservationTable,
    node: *const c_char,
    start: i64,
    end: i64,
    exclude_agv: *const c_char,
) -> *mut c_char {
    ffi_guard!(std::ptr::null_mut(), {
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return std::ptr::null_mut(),
        };
        let node_str = match c_to_str(node) {
            Some(s) => s,
            None => return std::ptr::null_mut(),
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return std::ptr::null_mut(),
        };
        let exclude = c_to_opt_str(exclude_agv);

        let conflicts = table.node_conflicts(node_str, span, exclude);
        let csv = conflicts.join(",");
        match CString::new(csv) {
            Ok(cs) => cs.into_raw(),
            Err(_) => std::ptr::null_mut(),
        }
    })
}

/// Returns conflicts on an edge as a comma-separated C string.
/// Caller must free the returned string using [`reservation_table_free_string`].
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_edge_conflicts_csv(
    tbl: *const ReservationTable,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    exclude_agv: *const c_char,
) -> *mut c_char {
    ffi_guard!(std::ptr::null_mut(), {
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return std::ptr::null_mut(),
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return std::ptr::null_mut(),
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return std::ptr::null_mut(),
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return std::ptr::null_mut(),
        };
        let exclude = c_to_opt_str(exclude_agv);

        let conflicts = table.edge_conflicts(src_str, dst_str, span, exclude);
        let csv = conflicts.join(",");
        match CString::new(csv) {
            Ok(cs) => cs.into_raw(),
            Err(_) => std::ptr::null_mut(),
        }
    })
}

/// Frees a string allocated by Rust.
/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn reservation_table_free_string(s: *mut c_char) {
    ffi_guard!((), {
        if !s.is_null() {
            drop(CString::from_raw(s));
        }
    });
}

// ---------------------------------------------------------------------------
// Transaction C-ABI
// ---------------------------------------------------------------------------

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_begin(agv_id: *const c_char) -> *mut ReservationTransaction {
    ffi_guard!(std::ptr::null_mut(), {
        let agv = match c_to_str(agv_id) {
            Some(s) => s,
            None => return std::ptr::null_mut(),
        };
        Box::into_raw(Box::new(ReservationTransaction::begin(agv)))
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_destroy(tx: *mut ReservationTransaction) {
    ffi_guard!((), {
        if valid_transaction_mut(tx).is_some() {
            drop(Box::from_raw(tx));
        }
    });
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_stage_node(
    tx: *mut ReservationTransaction,
    node: *const c_char,
    start: i64,
    end: i64,
    capacity: usize,
) -> bool {
    ffi_guard!(false, {
        let transaction = match valid_transaction_mut(tx) {
            Some(t) => t,
            None => return false,
        };
        let node_str = match c_to_str(node) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        let cap = if capacity == 0 { 1 } else { capacity };
        transaction.stage_node_with_cap(node_str, span, cap);
        true
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_stage_edge(
    tx: *mut ReservationTransaction,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
    capacity: usize,
) -> bool {
    ffi_guard!(false, {
        let transaction = match valid_transaction_mut(tx) {
            Some(t) => t,
            None => return false,
        };
        let src_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let dst_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        let cap = if capacity == 0 { 1 } else { capacity };
        transaction.stage_edge_with_cap(src_str, dst_str, span, cap);
        true
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_staged_count(tx: *const ReservationTransaction) -> usize {
    ffi_guard!(0, {
        match valid_transaction_ref(tx) {
            Some(t) => t.staged_count(),
            None => 0,
        }
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_can_commit(
    tx: *const ReservationTransaction,
    tbl: *const ReservationTable,
) -> bool {
    ffi_guard!(false, {
        let transaction = match valid_transaction_ref(tx) {
            Some(t) => t,
            None => return false,
        };
        let table = match valid_table_ref(tbl) {
            Some(t) => t,
            None => return false,
        };
        transaction.can_commit(table)
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_commit(
    tx: *mut ReservationTransaction,
    tbl: *mut ReservationTable,
) -> bool {
    ffi_guard!(false, {
        let transaction = match valid_transaction_mut(tx) {
            Some(t) => t,
            None => return false,
        };
        let table = match valid_table_mut(tbl) {
            Some(t) => t,
            None => return false,
        };
        transaction.commit(table).is_ok()
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn transaction_rollback(tx: *mut ReservationTransaction) {
    ffi_guard!((), {
        if let Some(transaction) = valid_transaction_mut(tx) {
            transaction.rollback();
        }
    });
}

// ---------------------------------------------------------------------------
// Execution Commitment Ledger C-ABI
// ---------------------------------------------------------------------------

#[no_mangle]
pub extern "C" fn ledger_create() -> *mut ExecutionCommitmentLedger {
    ffi_guard!(std::ptr::null_mut(), {
        Box::into_raw(Box::new(ExecutionCommitmentLedger::new()))
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn ledger_destroy(ledger: *mut ExecutionCommitmentLedger) {
    ffi_guard!((), {
        if ledger.is_null()
            || !ledger.is_aligned()
            || ledger.cast::<u64>().read() != EXECUTION_COMMITMENT_LEDGER_MAGIC
        {
            return;
        }
        (*ledger).magic = 0;
        drop(Box::from_raw(ledger));
    });
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn ledger_commit_hop(
    ledger: *mut ExecutionCommitmentLedger,
    agv_id: *const c_char,
    src: *const c_char,
    dst: *const c_char,
    start: i64,
    end: i64,
) -> bool {
    ffi_guard!(false, {
        let l = match valid_ledger_mut(ledger) {
            Some(x) => x,
            None => return false,
        };
        let agv = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let s_str = match c_to_str(src) {
            Some(s) => s,
            None => return false,
        };
        let d_str = match c_to_str(dst) {
            Some(s) => s,
            None => return false,
        };
        let span = match Interval::try_new(start, end) {
            Ok(s) => s,
            Err(_) => return false,
        };
        l.commit_hop(agv, s_str, d_str, span);
        true
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn ledger_complete_hop(
    ledger: *mut ExecutionCommitmentLedger,
    agv_id: *const c_char,
    node: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let l = match valid_ledger_mut(ledger) {
            Some(x) => x,
            None => return false,
        };
        let agv = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        let n_str = match c_to_str(node) {
            Some(s) => s,
            None => return false,
        };
        l.complete_hop(agv, n_str);
        true
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn ledger_has_active_commitment(
    ledger: *const ExecutionCommitmentLedger,
    agv_id: *const c_char,
) -> bool {
    ffi_guard!(false, {
        let l = match valid_ledger_ref(ledger) {
            Some(x) => x,
            None => return false,
        };
        let agv = match c_to_str(agv_id) {
            Some(s) => s,
            None => return false,
        };
        l.has_active_commitment(agv)
    })
}

/// # Safety
/// Non-null handles must refer to live allocations of the declared type. Strings
/// must be NUL-terminated and readable. Buffers must cover their declared lengths.
/// Callers must synchronize access, grant exclusive access to mutable arguments,
/// and release owned handles or returned strings exactly once with their destructor.
#[no_mangle]
pub unsafe extern "C" fn ledger_active_count(ledger: *const ExecutionCommitmentLedger) -> usize {
    ffi_guard!(0, {
        match valid_ledger_ref(ledger) {
            Some(x) => x.active_count(),
            None => 0,
        }
    })
}

#[no_mangle]
pub extern "C" fn reservation_core_ffi_unwind_probe() -> i32 {
    ffi_guard!(-1, {
        panic!("intentional_ffi_unwind_probe");
    })
}

/// Distinct status for an optimistic transaction whose snapshot became stale.
pub const RES_ERR_EPOCH_MISMATCH: i32 = -4101;

/// # Safety
/// Handles must be live allocations. Output must be writable and aligned.
/// Callers must synchronize all accesses to the table.
#[no_mangle]
pub unsafe extern "C" fn res_table_epoch(
    table: *const ReservationTable,
    out_epoch: *mut u64,
) -> i32 {
    ffi_guard!(-1, {
        let Some(table) = valid_table_ref(table) else {
            return -1;
        };
        if out_epoch.is_null() || !out_epoch.is_aligned() {
            return -1;
        }
        *out_epoch = table.epoch();
        0
    })
}

/// # Safety
/// Handles must be live allocations and agv_id must be a readable NUL-terminated string.
/// Callers must synchronize all accesses to the table.
#[no_mangle]
pub unsafe extern "C" fn res_tx_begin_at_epoch(
    table: *const ReservationTable,
    agv_id: *const c_char,
    expected_epoch: u64,
) -> *mut ReservationTransaction {
    ffi_guard!(std::ptr::null_mut(), {
        let Some(table) = valid_table_ref(table) else {
            return std::ptr::null_mut();
        };
        let Some(agv) = c_to_str(agv_id) else {
            return std::ptr::null_mut();
        };
        if table.epoch() != expected_epoch {
            return std::ptr::null_mut();
        }
        Box::into_raw(Box::new(ReservationTransaction::begin_at_epoch(
            agv,
            expected_epoch,
        )))
    })
}

/// # Safety
/// Handles must be live allocations of the declared types with exclusive access.
#[no_mangle]
pub unsafe extern "C" fn res_tx_commit_status(
    tx: *mut ReservationTransaction,
    table: *mut ReservationTable,
) -> i32 {
    ffi_guard!(-1, {
        let Some(tx) = valid_transaction_mut(tx) else {
            return -1;
        };
        let Some(table) = valid_table_mut(table) else {
            return -1;
        };
        match tx.commit(table) {
            Ok(()) => 0,
            Err(TransactionError::EpochMismatch { .. }) => RES_ERR_EPOCH_MISMATCH,
            Err(_) => -1,
        }
    })
}
