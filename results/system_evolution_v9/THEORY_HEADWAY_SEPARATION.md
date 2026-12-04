# Theorem 2. Headway separation under a block reservation contract

## Contract

A transfer vehicle must hold an exclusive block for an uninterrupted stroke of length $L>0$ from one invariant refuge to another. Its swept center can approach the aisle centerline only during this stroke. The block excludes every mainline center in the closed interval $[y_b-g,y_b+g]$ for all stroke times, with $g$ at least the sum of radii and the clearance margin. Mainline centers are labeled and ordered by perfectly periodic realized arrival times $t_j=\phi+jh$ at the bay coordinate $y_b$. In the witness stream they move uniformly at $v_{\rm ext}>0$. The certified motion class for each reported mainline center is independent forward motion in $[0,v_{\rm ext}]$, including stops. The clock and roster are trusted, and the feed covers every track that can reach the block. A new arrival without prior inclusion is outside the claim. Bay approach, parking, sidewall and peer constraints are separately certified. Write $T_{\rm cross}=L+2g/v_{\rm ext}$ for the effective crossing clearance time, and $\tau_{\rm nom}=\tau_{\rm obs}+\tau_{\rm act}$.

A heartbeat at $c$ observes $y_j(c)=y_b+v_{\rm ext}(c-t_j)$. The application boundary is $a$. A screen with lag $\ell\ge a-c$ excludes $[y_j(c),y_j(c)+v_{\rm ext}(\ell+u)]$ at stroke offset $u\in[0,L]$. Fresh adaptive uses $\ell=a-c=\tau_{\rm nom}$ because frame age at decision is $\tau_{\rm obs}$. Under detectable loss/freeze it uses the age of the last accepted capture plus $\tau_{\rm act}$. Fixed uses $\ell=D_{\max}+\tau_{\rm nom}$ including when fresh. The worst outage budget is measured as additional capture age. In-budget age is required for fixed reach to contain the physical tracks.

## Window calculation

For a given track, intersection with the block at any stroke time occurs exactly when

\[
y_j(c)\le y_b+g\quad\text{and}\quad y_j(c)+v_{\rm ext}(\ell+L)\ge y_b-g.
\]

The intervals at successive $u$ are nested, so the second endpoint can be evaluated at $L$. In capture-clock coordinates this makes each track forbid the closed interval $[t_j-(\ell+L+g/v_{\rm ext}),\,t_j+g/v_{\rm ext}]$. With fresh constant latency, translation by $\tau_{\rm nom}$ converts it to the application clock without changing its width. The width of the forbidden interval is $\ell+T_{\rm cross}$. A period has exactly one open complement of length

\[
W(\ell,h)=\max\{0,h-\ell-T_{\rm cross}\}.
\]

At equality the closed intervals touch and no admissible launch exists. For a countable lattice truncated to a complete relevant roster the same calculation applies wherever the adjacent witnesses are present. Raw instantaneous exclusion intervals ($L=0$) overlap or touch when $h\le\ell+2g/v_{\rm ext}$. At larger $h$, intervals for **full-stroke launches** can still overlap because a raw gap can be too short to reserve. This is the mechanism at the wider of the benchmark's separation headways.

## Consequences and boundaries

- For $h\le\tau_{\rm nom}+T_{\rm cross}$, both screens have empty launch windows even with all fresh frames.
- For $\tau_{\rm nom}+T_{\rm cross}<h\le D_{\max}+\tau_{\rm nom}+T_{\rm cross}$, the fresh adaptive screen has a nonempty launch window and the fixed screen has an empty window. The fixed conclusion also holds at a frozen anchor since, at every capture phase, the fixed blocked intervals cover the capture clock. Its throughput under this reservation contract is zero. The requested strict band $\tau_{\rm nom}+T_{\rm cross}<h<D_{\max}+T_{\rm cross}$ is a strict subband when $\tau_{\rm nom}>0$. The strip from $D_{\max}+T_{\rm cross}$ through $D_{\max}+\tau_{\rm nom}+T_{\rm cross}$ remains in the separation band. $D_{\max}+T_{\rm cross}$ would be the upper edge under a convention where $D_{\max}$ denotes the entire fixed lag.
- For $h>D_{\max}+\tau_{\rm nom}+T_{\rm cross}$ both have an open window per period under fresh sensing. If demand admits at most one request per period, it is queued before both corresponding windows, and an execution tick lies in each window, both can sustain the same one-per-period admitted throughput. Fixed windows remain narrower and neither wait equality nor finite-horizon completion equality follows. A window wider than the hold period guarantees a tick for every phase. With a single isolated track and persistent fresh sensing, late windows recur without any need for a periodic-spacing argument. The v2.0.0 adaptive–fixed tie on sparse scenes is an observed equality for those policies and draws.

## Positive service and safety with detectable outages

An admissible launch in a fresh window completes within $L$ if a request is pending, the stroke is feasible and selected, and the certificate remains executable. A positive lower density of such fresh opportunities while there is demand gives a positive long-run service rate for this policy. Under permanent backlog, take disjoint intervals, each with a fresh admissible execution slot whose associated ORCA proposal selects the stroke. If such a slot is busy, a prior stroke already guarantees a completion by $L$ after that slot. Otherwise the current request can take that slot and finish within $L$. A set of these slots more than $2L$ apart yields distinct completed services. In particular a contiguous fresh application stretch longer than $h+\Delta$ contains a certified slot when $W>\Delta$ on a grid of spacing $\Delta$. Repeated bounded-gap stretches yield positive service for a controller that selects the stroke at these slots. Duty cycle alone cannot guarantee it. Short bursts repeated at every admissible interval can erase all opportunities even at much less than 100% loss. The finite benchmark measures completed requests rather than inferring throughput from duty cycle.

For safety, a launched stroke commits an executable ramp ending at rest in the far refuge. Every committed hold was screened against the entire excluded block, exact peer replay and surveyed walls at issuance. Under the stated bound, a mainline track at a matched absolute time lies in that issuance reach set. New trusted position anchors are consistent with their propagated predecessors. For $c'\ge c$, $z'\in[z,z+v_{\rm ext}(c'-c)]$ implies $[z',z'+v_{\rm ext}(t-c')]\subseteq[z,z+v_{\rm ext}(t-c)]$ for $t\ge c'$. A missing or repeated capture preserves the old anchor and gives equality at matched times. With fixed issuance one retains the original certificate at absolute times even if a newly recomputed fixed screen is larger. Thus loss/freeze cannot invalidate an issued stroke or its zero terminal extension. When the robot is waiting, the whole-rail invariant refuge supplies a feasible stationary fallback. Induction over committed commands proves zero contact in this ideal model under the contract. The proof requires centralized, known-command replay, a trusted roster and heartbeat, and reliable atomic execution. Synthetic overspeed and stale payload accepted as fresh falsify separate containment assumptions.

## Numerical witness used in the benchmark

$L=4$ s, $g=.584$ m, $v_{\rm ext}=1.15$ m/s, $\Delta=.25$ s, $\tau_{\rm nom}=.50$ s and $D_{\max}=8$ s. The effective clearance time is $5.01565217$ s. The exact fresh and fixed thresholds are $5.51565217$ s and $13.51565217$ s. The requested narrower upper edge is $13.01565217$ s. The registered H3 and H4 use $h=7,9,11$ s. The absolute rail gap at rest is 0.56 m. A 16-hold stroke with endpoint increments/decrements of .19 m/s integrates to 2.28 m and returns to rest. The independent auditor evaluates the actual disk trajectories, not the reservation exclusion interval. These are F1 and F2 results for the stated contract.
