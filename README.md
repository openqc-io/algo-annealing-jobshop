# Job-Shop Scheduling (Annealing)

> Solve job-shop scheduling via annealing with QUBO encoding. Each job has ordered tasks assigned to machines with durations. Minimizes makespan (latest completion time). Real-world operations research problem used in manufacturing, logistics, and project management. Based on Venturelli et al., Physical Review X (2015).

## At a glance

| | |
|---|---|
| Slug | `annealing-jobshop` |
| Qubits | 12 |
| Industries | logistics |
| Techniques | annealing |
| Difficulty | intermediate |
| Computation model | annealing |
| Access | `open` |
| License | Apache-2.0 |

## How it works

No circuit — this is an annealing algorithm. `template.py` emits the
time-indexed QUBO of Venturelli, Marchand & Rojo, *Quantum Annealing
Implementation of Job-Shop Scheduling*, Phys. Rev. X 5, 031040 (2015):
binary `x_{o,t} = 1` iff operation `o` starts at time `t`, with quadratic
penalties for (1) each operation starting exactly once, (2) precedence
within a job, (3) two operations overlapping on the same machine — plus a
small linear early-finish bias on each job's last operation (kept below the
constraint gap) to prefer shorter makespans.

**Default instance (TINY, 12 variables)**: 2 jobs × 2 machines, unit
durations, horizon 3. Job 0 = machine 0 → machine 1; Job 1 = machine 1 →
machine 0. Optimal makespan is 2 (jobs run in parallel, then swap machines).

**Inputs** (all optional — `{}` runs the demo):

- `jobs`: list of jobs, each an ordered list of `[machine, duration]`
- `horizon`: number of discrete start slots (default 3)
- `num_reads`: annealing samples (default 2000)

**Output**: decoded `schedule` (per-job start/end per operation), `valid`,
`makespan` (reported **only** for a fully valid schedule), and a
`violations` object (`no_start`, `multiple_starts`, `precedence`,
`machine_conflicts`) re-checked on the decoded schedule — annealing is a
heuristic and may return infeasible samples; they are flagged, not hidden.

## How to run

### Python SDK

```python
from openqc import OpenQC

qc = OpenQC(api_key="oqc_...")           # see openqc.io → Settings → API Keys
result = qc.algorithm.run("annealing-jobshop", input_data={})
print(result)
```

`input_data` is required (use `{}` if the algorithm takes no parameters).
`run()` polls until the job completes; pass `wait=False` to return the job id immediately.

### HTTP API

```bash
curl -X POST https://openqc.io/v1/jobs/algorithms/annealing-jobshop/run \
  -H "Authorization: Bearer $OPENQC_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"input_data": {}, "backend": "auto"}'
```

Returns a job id; poll `GET /v1/jobs/{job_id}` until `status=completed`.

### CLI

A dedicated `openqc algorithm run ...` command is on the roadmap (Phase 9). Until then, use the SDK or HTTP examples above.

## References

- https://doi.org/10.1103/PhysRevX.5.031040

---
Maintained by the OpenQC team. See [CONTRIBUTING.md](https://github.com/openqc-io/algorithms-index/blob/main/CONTRIBUTING.md) for how to propose changes.
