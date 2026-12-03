# Conditional recursive feasibility and zero-contact invariance

## System and information state

Let \(\Delta=0.25\,\mathrm{s}\). Robot \(i\) has disk radius \(r_i\) and state \((p_i,\psi_i,v_i,\omega_i)\). A command gives an endpoint speed and a yaw rate. Over one hold the speed changes linearly and \(\dot p_i=v_i(\cos\psi_i,\sin\psi_i)\), \(\dot\psi_i=\omega_i\). The limits are type-specific and include acceleration, braking, reverse and yaw. This model permits continuous translation and bounded yaw with instantaneous changes of yaw rate at tick boundaries. Let \(\mathcal S\) require strictly positive physical clearance between every live pair and from every wall, including clearance from the intruder. The formal disk and wall calculations use a reserve \(\epsilon=4\) mm.

The augmented state includes the fleet states, the committed one-tick command, the timestamped observation history and external-position belief, the live roster, and the retained finite plan. At decision time \(t_k\), the measurements have stamp \(s_k=\max(0,t_k-\Delta)\). Exact replay uses the last executed commands to reconstruct \(x(t_k)\) and the immutable queued commands to reach \(x(t_{k+1})\). Thus the controlled portion of the new plan starts at \(t_{k+1}\), up to 0.50 s after the observations. The immutable prefix was previously certified and is covered at launch by the initial-state check. For an installation with variable latency bounded by these delays, this proof requires timestamped replay of the actual immutable prefix and every alternative execution timeline allowed by the scheduler. The implementation exercises the fixed one-tick queues.

## Assumptions

1. Static wall segments and disk radii are exact. The dynamics, actuator limits, timestamped fleet states and command replay match execution. The joint verifier sees the entire controlled roster and all committed fleet commands on a reliable channel distinct from external perception. All live robots accept the jointly chosen command buffer. Roster deletions model disappearance at an exit, with subsequent motion physically separated from the simulated workspace. There are no unannounced admissions, walls, or vehicles.
2. The only external body is a disk of known radius \(r_e=0.28\) m. At time zero its center is on the mapped lane \(x=x_e\), with coordinate in the known interval \([y_{\min},y_{\max}]\). It remains on that lane up to the fixed downstream endpoint \(y_e\), can wait or stop, and has \(0\le \dot y\le v_{\max}^{\rm ext}=1.15\) m/s almost everywhere. The lane keeps the external disk clear of the static walls. There is no respawn. Constant-velocity passage with a release time is the benchmark trajectory within this wider model.
3. The external position reports are exact at their timestamp when at least one observer has range and wall line of sight. A missing report from that synchronized observer set excludes only points visible to it. The visibility partition is valid for this mapped lane, which the occluding walls do not cross. The model allows confirmed occlusion and excludes false negatives and silent dropout. Measurement error would require a containing observation set and a conservative visibility partition.
4. Each initial augmented state contains the true exterior state and a verified committed prefix and backup plan. The benchmark begins at rest, checks every shared start, and installs the all-zero plan only when it satisfies the terminal condition. The complete suffix is retained and available to the actuator before any optional search can change it. For a real-time implementation the handoff must be atomic and preserve that suffix through a missed computation deadline. This synchronous study measures compute time and does not exercise a hardware watchdog.

## Occlusion and reachable occupancy

Let \(B_k\) be a closed union of lane intervals representing possible intruder centers at \(s_k\). For any \(d\ge0\) define

\[
R_d([a,b])=[a,\min(y_e,b+v_{\max}^{\rm ext}d)],\qquad R_d(B)=\bigcup_{I\subset B}R_d(I),
\]

where the union is over the interval components of \(B\). This is the exact forward center set for the bounded northbound kinematics and cap. The update propagates the old posterior by the difference in stamps. A detection intersects that prior with the observed singleton. With no detection, intersect with the region hidden to all active observers at that stamp and take interval closures. The kernel partitions the mapped lane using intersections with rays through wall endpoints and sensor-range crossings. Visibility is constant in the interiors of the resulting lane cells. Endpoint checks and taking closures cover boundary ties. In the degenerate case of an observer on the lane the algorithm retains the prior, which preserves containment. The posterior obeys

\[
y(s_k)\in B_k\subseteq R_{s_k-s_{k-1}}(B_{k-1}).
\]

The upper visibility-shadow boundary of each component produces a phantom cone capped at the lane end. The hidden interval itself remains in the tube because an intruder can wait. For control substep \([t,t+\Delta]\), the algorithm uses each segment of \(R_{t+\Delta-s_k}(B_k)\) with disk inflation by \(r_e\). Monotonicity in elapsed time makes this a continuous-time over-approximation throughout the substep. An exact sighting receives the same future speed envelope. In particular, it does not become a known future velocity. The mapped-lane and no-respawn assumptions are needed for this construction.

## Swept verification and terminal set

For a twice differentiable center curve with acceleration norm bounded by \(A\), the linear interpolation error on a subinterval of length \(h\) is at most \(Ah^2/8\). For the unicycle hold, \(A\le |v_{\rm end}-v_{\rm start}|/\Delta+\max(|v_{\rm start}|,|v_{\rm end}|)|\omega|\). Integrating the scalar second-derivative error against the interpolation kernel, then taking the supremum over unit projection directions, gives the bound in Euclidean norm. For relative robot motion the two bounds add. Exact chord-to-segment distance for walls and lane segments and exact relative chord-to-origin distance for pairs, minus radii and chord errors, lower-bound true swept clearance. Recursive subdivision certifies a buffered substep only if every resolved subinterval has lower bound above \(\epsilon\). An ambiguous leaf rejects the proposal. Distances of the segment surrogates are exact geometric calculations in real arithmetic. The software evaluates them in floating point with a tolerance and margin.

For a predicted posterior \(B\), define \(F_\infty(B)=[\inf B,y_e]\) if \(B\ne\emptyset\) and the empty set otherwise. A terminal state has all observed live robots at zero translational and angular velocity, separated by more than \(\epsilon\) from one another and walls after radius subtraction, and separated from the entire inflated \(F_\infty(B)\) by the same margin. The kernel uses the belief propagated to the start of the editable plan. Its infimum is the same as the belief at the end because waiting is admissible. A zero command preserves the robot positions and separation. Subsequent admissible posteriors cannot move the infimum backwards, so the terminal set is robustly invariant under zero commands. Just stopping outside a finite-horizon reachable tube would not establish this property.

The requested viability set \(\mathcal C=\{z:\exists\pi\ \forall t\ge0,\ x^\pi(t)\in\mathcal S\}\) can be defined on the augmented state \(z\). Under external uncertainty, the certified result uses the stronger quantifier \(\exists \pi\,\forall y(\cdot)\) admissible with the belief. States with a verified prefix, verified suffix and this terminal hold form a constructive subset of that robust viability set. The stationary terminal set is a further subset. In particular, a stationary robot on the crossing lane while the intruder may still arrive is outside this terminal set.

## Theorem

**Under assumptions 1–4, the retained-plan `OccReach_BackupCBF_Filter` and `OccReach_Viability_MPC` remain recursively feasible and the live fleet has zero contact for all time.** The statement also applies to the neural proposal when passed through the same joint filter. It covers every realized intruder motion satisfying the model and posterior assumptions.

**Proof.** At the initial tick the locked input is certified throughout its execution interval. The retained first editable plan reaches the stationary terminal set. Suppose at tick \(k\) that the locked prefix is safe and a joint editable plan is certified. Its first command is committed and will execute at tick \(k+1\). At the next decision, exact replay reconstructs its predicted endpoint for the new editable start. For every absolute future time \(t\) shared by the old and new plans, the semigroup property of \(R_d\), posterior nesting and monotonicity give

\[
 R_{t-s_{k+1}}(B_{k+1})\subseteq R_{t-s_k}(B_k).
\]

The previously certified tail uses the same dynamics, clearance constraints and command limits. Removing an exited robot only removes constraints. The shifted tail is therefore still feasible. Append one zero command at its terminal state, which remains safe by terminal invariance. This supplies a feasible plan even when the optimizer proposes no new plan. Every accepted replacement has the same guarantees because the verifier checks its entire finite path and terminal hold. Inducting over ticks covers the locked prefix and every executed first step, including intersample times. The proof applies to a stored feasible plan and does not require global optimization or a particular candidate objective. \(\square\)

In code the backup filter tests one proposed joint command followed by max braking to zero, with speed reductions and single-mover alternatives when its ORCA proposal fails. The MPC searches a finite library of joint feedback templates for five steps and appends up to six braking holds. Its objective evaluates tracking, effort and right-hand preference. Both reserve the shifted suffix as a feasible candidate. The extra zero holds also cover the discrete braking ramp for all allowed forward and reverse speeds. This is a backup-CBF construction via the feasible backup set and a certified discrete transition. There is no differentiability requirement for its minimum-margin clearance, and no reliance on a one-step differential CBF inequality. The standalone neural arm and the analytical hybrid have separate mechanisms and are outside the theorem.

## Falsifiers and liveness

- A free-space intruder at distance \(d>r_i+r_e\) can drive straight into a stopped robot within \((d-r_i-r_e)/v_{\max}^{\rm ext}\). Zero robot speed, static walls, bounded delay, and present clearance alone do not give an invariant terminal set. The native self-check rejects the lane analogue and accepts a laterally separated hold.
- Consider a buffered trajectory using the predicted reachable front \(b+v_{\max}^{\rm ext}d\) at time \(d>0\). An intruder starting at \(b\) at \(1.3v_{\max}^{\rm ext}\) is ahead of that front by \(0.3v_{\max}^{\rm ext}d\) before the cap. A silent missed detection can instead delete a whole feasible component. In either case the old certificate need not cover the realized trajectory. The stress experiment records prior/posterior containment misses independently of physical contacts.
- The theorem permits a joint hold forever. Even with nonempty safe continuations, the finite proposal library, right-hand costs, and stationary set can stop progress. A liveness theorem would need additional assumptions about viable passing geometry, arbitration and exogenous progress, plus a progress argument. Completion, mutual stop and livelock in this package are empirical outcomes.

[Native verifier](../../experiments/decoupled_v6/l2_occlusion_viability/control_kernel_v6.cpp) · [Results](DECOUPLED_V6_SUMMARY_MANIFEST.json) · [Benchmark report](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py)
