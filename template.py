"""Job-shop scheduling via annealing — time-indexed QUBO formulation
after Venturelli, Marchand & Rojo, "Quantum Annealing Implementation
of Job-Shop Scheduling", Phys. Rev. X 5, 031040 (2015).

Binary variables x_{o,t} = 1 iff operation o starts at time t.
Three penalty families (all quadratic):
  1. one-start:   each operation starts exactly once
                  A * (sum_t x_{o,t} - 1)^2
  2. precedence:  consecutive operations of a job cannot overlap or
                  run out of order: A * x_{o,t} x_{o+1,t'} for
                  t' < t + duration(o)
  3. machine:     two operations on the same machine cannot overlap:
                  A * x_{i,t} x_{j,t'} when [t, t+p_i) and
                  [t', t'+p_j) intersect
Plus a small linear bias (eps * t on each job's LAST operation) that
prefers early completion, i.e. a shorter makespan; eps is kept well
below the constraint gap so it can never pay to violate a constraint.

TINY demo default (12 variables): 2 jobs x 2 machines, unit durations,
horizon 3.  Job 0 = machine 0 then machine 1; Job 1 = machine 1 then
machine 0.  Optimal makespan is 2 (both jobs run in parallel, then
swap machines).  Limits: horizon 1..50, total operations <= 50.

Sandbox: no imports — pure dict construction on Python built-ins.
See vortex_common.algorithm_executor.validate_template_ast.
"""

# jobs: list of jobs; each job is an ordered list of [machine, duration]
_DEFAULT_JOBS = [
    [[0, 1], [1, 1]],
    [[1, 1], [0, 1]],
]
_DEFAULT_HORIZON = 3

_PENALTY = 10.0
_MAKESPAN_EPS = 0.5

# build()/interpret() run inline in vortex-job's event loop (no timeout);
# the QUBO build is O(ops^2 * horizon^2), so both must be capped up front.
_MAX_OPS = 50
_MAX_HORIZON = 50


def _fail(message):
    """Abort with a descriptive server-side log line. The sandbox exposes
    no exception classes, so raise via a KeyError carrying the message
    (executor logs it; the API returns its generic failure envelope)."""
    return {}[message]


def _resolve_horizon(input_data):
    """Coerce + bound the horizon (shared by build and interpret)."""
    horizon = int(input_data.get("horizon", _DEFAULT_HORIZON))
    if horizon < 1 or horizon > _MAX_HORIZON:
        _fail(f"jobshop: horizon must be between 1 and {_MAX_HORIZON} "
              f"(got {horizon}); variables = total_ops * horizon")
    return horizon


class AlgorithmTemplate:

    def build(self, input_data, ctx):
        backend = ctx.get("backend", "auto") if isinstance(ctx, dict) else "auto"
        jobs = _normalize_jobs(input_data.get("jobs", _DEFAULT_JOBS))
        horizon = _resolve_horizon(input_data)
        return {
            "type": "annealing",
            "backend_id": backend if backend != "auto" else "vortex-annealing-sim",
            "provider": "vortex",
            "annealing_config": {
                "problem_type": "qubo",
                "qubo": _jobshop_to_qubo(jobs, horizon),
                "num_reads": input_data.get("num_reads", 1000),
            },
        }

    def interpret(self, raw_result, input_data):
        result = raw_result if isinstance(raw_result, dict) else {}
        jobs = _normalize_jobs(input_data.get("jobs", _DEFAULT_JOBS))
        horizon = _resolve_horizon(input_data)
        sample = result.get("best_sample", {})
        ops = _flatten_ops(jobs)

        # Decode start times: for each operation, the set of t with x=1
        starts = []
        multi_start = []
        no_start = []
        for o in range(len(ops)):
            chosen = [t for t in range(horizon) if sample.get(str(o * horizon + t), 0) == 1]
            if len(chosen) == 1:
                starts.append(chosen[0])
            elif len(chosen) == 0:
                starts.append(None)
                no_start.append(o)
            else:
                starts.append(min(chosen))  # earliest, but flagged
                multi_start.append(o)

        # Honest constraint re-check on the decoded schedule
        precedence_violations = []
        for j, job in enumerate(jobs):
            for k in range(len(job) - 1):
                o1 = _op_index(jobs, j, k)
                o2 = _op_index(jobs, j, k + 1)
                s1 = starts[o1]
                s2 = starts[o2]
                if s1 is not None and s2 is not None and s2 < s1 + job[k][1]:
                    precedence_violations.append({"job": j, "ops": [k, k + 1]})

        machine_conflicts = []
        for a in range(len(ops)):
            for b in range(a + 1, len(ops)):
                if ops[a][1] != ops[b][1]:
                    continue  # different machines
                sa = starts[a]
                sb = starts[b]
                if sa is None or sb is None:
                    continue
                if sa < sb + ops[b][2] and sb < sa + ops[a][2]:
                    machine_conflicts.append({
                        "machine": ops[a][1],
                        "ops": [list(ops[a][0]), list(ops[b][0])],
                    })

        valid = (
            not no_start and not multi_start
            and not precedence_violations and not machine_conflicts
        )

        # Schedule + makespan (only meaningful when valid)
        schedule = {}
        makespan = None
        for j, job in enumerate(jobs):
            entries = []
            for k, (machine, duration) in enumerate(job):
                s = starts[_op_index(jobs, j, k)]
                entries.append({
                    "op": k,
                    "machine": machine,
                    "duration": duration,
                    "start": s,
                    "end": (s + duration) if s is not None else None,
                })
                if s is not None:
                    end = s + duration
                    makespan = end if makespan is None else max(makespan, end)
            schedule[f"job_{j}"] = entries

        return {
            "schedule": schedule,
            "valid": valid,
            "makespan": makespan if valid else None,
            "violations": {
                "no_start": no_start,
                "multiple_starts": multi_start,
                "precedence": precedence_violations,
                "machine_conflicts": machine_conflicts,
            },
            "note": (
                "Constraints are re-checked on the decoded schedule, not "
                "inferred from the energy. makespan is reported only for "
                "a fully valid schedule; annealing is a heuristic and may "
                "return violating samples."
            ),
            "best_energy": result.get("best_energy"),
            "total_reads": result.get("total_reads", 0),
            "num_variables": len(ops) * horizon,
        }


def _normalize_jobs(jobs):
    """Coerce jobs to list-of-jobs of [machine:int, duration:int>=1]."""
    clean = []
    for job in jobs:
        cj = []
        for op in job:
            machine = int(op[0])
            duration = max(1, int(op[1]))
            cj.append([machine, duration])
        if cj:
            clean.append(cj)
    total_ops = sum(len(job) for job in clean)
    if total_ops > _MAX_OPS:
        # The QUBO build iterates op pairs x horizon^2 — bound it up front
        # (build/interpret run inline in vortex-job, no timeout).
        _fail(f"jobshop: {total_ops} operations exceeds the {_MAX_OPS}-op limit")
    return clean


def _flatten_ops(jobs):
    """Global op list: [(job,k), machine, duration] in job order."""
    ops = []
    for j, job in enumerate(jobs):
        for k, (machine, duration) in enumerate(job):
            ops.append([(j, k), machine, duration])
    return ops


def _op_index(jobs, j, k):
    idx = 0
    for jj in range(j):
        idx += len(jobs[jj])
    return idx + k


def _jobshop_to_qubo(jobs, horizon):
    """Time-indexed JSP QUBO (Venturelli et al. PRX 5, 031040) with
    '(i,j)' string keys (i <= j). Variable id = op_global * horizon + t.
    """
    ops = _flatten_ops(jobs)
    qubo = {}

    def add(u, v, val):
        key = f"({min(u, v)},{max(u, v)})"
        qubo[key] = qubo.get(key, 0.0) + val

    def var(o, t):
        return o * horizon + t

    lam = _PENALTY

    # 1. one-start: A*(sum_t x - 1)^2 -> -A on diagonal, +2A on pairs
    for o in range(len(ops)):
        for t1 in range(horizon):
            add(var(o, t1), var(o, t1), -lam)
            for t2 in range(t1 + 1, horizon):
                add(var(o, t1), var(o, t2), 2.0 * lam)

    # 2. precedence within each job
    for j, job in enumerate(jobs):
        for k in range(len(job) - 1):
            o1 = _op_index(jobs, j, k)
            o2 = _op_index(jobs, j, k + 1)
            p1 = job[k][1]
            for t1 in range(horizon):
                for t2 in range(horizon):
                    if t2 < t1 + p1:
                        add(var(o1, t1), var(o2, t2), lam)

    # 3. machine conflicts between different operations on the same machine
    for a in range(len(ops)):
        for b in range(a + 1, len(ops)):
            if ops[a][1] != ops[b][1]:
                continue
            pa = ops[a][2]
            pb = ops[b][2]
            for t1 in range(horizon):
                for t2 in range(horizon):
                    if t1 < t2 + pb and t2 < t1 + pa:  # intervals overlap
                        add(var(a, t1), var(b, t2), lam)

    # 4. makespan bias: prefer early starts of each job's last operation
    for j, job in enumerate(jobs):
        o_last = _op_index(jobs, j, len(job) - 1)
        for t in range(horizon):
            add(var(o_last, t), var(o_last, t), _MAKESPAN_EPS * t)

    return qubo
