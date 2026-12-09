"""Narrow Claude Code adapter: a single staged-job invocation, without MCP."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import local_job_broker as broker

ROOT = Path(__file__).resolve().parents[1]
COMMAND = "python scripts/claude_local_job.py"
CLOUD_WARNING = (
    "WARNING: Cloud VM storage is not your PC. The original is already in the cloud. "
    "The mapping, separate key and restored result stay on this VM and may be lost when it expires. "
    "Do not send these files to model chat, source control, or other services."
)
DENIAL = "BLOCKED: this worker can run only its staged job through the reviewed launcher."
OPERATIONS = {"mask":"mask_job", "restore":"restore_job"}
SCOPES = ("local", "cloud")


def command_allowed(role, payload):
    return (
        role in OPERATIONS and isinstance(payload,dict)
        and payload.get("hook_event_name") == "PreToolUse"
        and payload.get("tool_name") == "Bash"
        and isinstance(payload.get("cwd"),str)
        and Path(payload["cwd"]).resolve(strict=True) == ROOT
        and isinstance(payload.get("tool_input"),dict)
        and isinstance(cmd := payload["tool_input"].get("command"),str)
        and re.fullmatch(re.escape(COMMAND) + rf" run {role} (?:local|cloud) [0-9a-f]{{32}}",cmd) is not None
        and payload["tool_input"].get("dangerouslyDisableSandbox",False) is False
        and payload["tool_input"].get("run_in_background",False) is False
    )


def hosted_hint():
    return os.environ.get("CLAUDE_CODE_REMOTE","").lower() in {"1","true"}


def setup_scope(scope):
    if scope=="cloud":
        return cloud_config()
    if hosted_hint():
        raise ValueError("Cloud sessions cannot use the PC-local namespace")
    return None


def approval_file(root,job):
    return broker.protected(root/job)/"claude-dispatch.json"


# Owner-only, derived from the exact staged request after explicit Cloud staging.
# This is not a bearer token or proof against another process running as the owner.
def cloud_record(root, role, job, *, record_approval=False):
    directory = broker.protected(root/job)
    raw = broker.read_regular(directory/"request.json", broker.MAX_MSG, private=True)
    request = json.loads(raw)
    if not isinstance(request,dict) or request.get("kind") != (
        "mask" if role == "mask" else "restore-result"
    ):
        raise ValueError("cloud approval operation mismatch")
    digest = hashlib.sha256(raw).hexdigest()
    expected = {"v":1,"scope":"cloud","role":role,"job_id":job,"request_sha256":digest}
    marker = directory/"claude-cloud-approval.json"
    if record_approval:
        broker.write_new(marker,json.dumps(expected,sort_keys=True).encode("ascii"))
    elif json.loads(broker.read_regular(marker,512,private=True)) != expected:
        raise ValueError("cloud staging approval mismatch")
    return digest


def permit(root,role,scope,job):
    marker=approval_file(root,job)
    wanted={"role":role,"scope":scope,"until":int(time.time())+300}
    raw=json.dumps(wanted).encode("ascii")
    try:
        # The Windows private reader maps missing files to a generic hold.
        # Create the first ticket atomically; only read a proven existing ticket.
        broker.write_new(marker,raw)
        return
    except FileExistsError:
        previous=json.loads(broker.read_regular(marker,256,private=True))
    if (previous.get("role")==role and previous.get("scope")==scope
            and type(previous.get("until")) is int and int(time.time())<=previous["until"]):
        return
    marker.unlink()
    broker.write_new(marker,raw)


def consume(root,role,scope,job):
    marker=approval_file(root,job)
    wanted=json.loads(broker.read_regular(marker,256,private=True))
    if (wanted.get("role")!=role or wanted.get("scope")!=scope or type(wanted.get("until")) is not int
            or not int(time.time())<=wanted["until"]<=int(time.time())+300):
        raise ValueError("reviewed hook did not authorize this dispatch")
    marker.unlink()  # One consumer; the broker also atomically claims the actual job.


PROBE_PHASES = (
    "entered", "payload-decoded", "command-allowed",
    "workspace-opened", "approval-checked", "ticket-issued",
)
PROBE_SECONDS = 180


def probe_dir():
    # Do not call cloud_config(): observations must not change the dispatch scope.
    home = broker.protected(Path.home()/".financial-privacy-claude-cloud")
    return broker.protected(home/"hook-probe")


def probe_deadline(d):
    raw = broker.read_regular(d/"armed-until",32,private=True)
    end = int(raw)
    if not 0 <= end-int(time.time()) <= PROBE_SECONDS:
        raise ValueError("probe inactive")


def probe_stage(phase):
    if broker.WINDOWS or phase not in PROBE_PHASES:
        return
    try:
        d = probe_dir()
        probe_deadline(d)
        broker.write_new(d/phase,b"1")
    except (OSError,ValueError,TypeError):
        # Diagnostics never change the outcome of the guarded operation.
        pass


def cloud_probe(action,base):
    d = broker.protected(base/"hook-probe",create=action=="arm")
    if action=="arm":
        for name in ("armed-until", *PROBE_PHASES):
            p=d/name
            if not p.is_symlink():
                p.unlink(missing_ok=True)
            elif name=="armed-until":
                raise ValueError("unexpected probe marker")
        broker.write_new(d/"armed-until",str(int(time.time())+PROBE_SECONDS).encode("ascii"))
        return {"state":"HOOK_PROBE_ARMED","seconds":PROBE_SECONDS}
    probe_deadline(d)
    phases=[]
    for name in PROBE_PHASES:
        try:
            if broker.read_regular(d/name,1,private=True)==b"1":
                phases.append(name)
        except (OSError,ValueError):
            continue
    return {"state":"HOOK_PROBE_READ","phases":phases}


def guard(role):
    phase='hook-validate'
    probe_stage('entered')
    try:
        raw = sys.stdin.buffer.read(broker.MAX_MSG + 1)
        if len(raw)>broker.MAX_MSG:
            raise ValueError("invalid hook input")
        payload=json.loads(raw)
        probe_stage("payload-decoded")
        if command_allowed(role,payload):
            _,scope,job=payload["tool_input"]["command"].rsplit(" ",3)[-3:]
            probe_stage("command-allowed")
            phase='hook-scope'
            setup_scope(scope)
            phase='hook-ticket'
            root = broker.job_root()
            probe_stage("workspace-opened")
            if scope == "cloud":
                phase='hook-cloud-approval'
                cloud_record(root,role,job)
                probe_stage("approval-checked")
            permit(root,role,scope,job)
            probe_stage("ticket-issued")
            return 0  # Keep Claude's normal permission checks; do not auto-approve.
    except (OSError,ValueError,TypeError,RuntimeError,AttributeError) as exc:
        broker.trace_failure(phase,exc)
    print(DENIAL,file=sys.stderr)
    if hosted_hint():
        print(CLOUD_WARNING,file=sys.stderr)
    return 2


def cloud_config(create=False):
    if broker.WINDOWS:
        raise ValueError("cloud workspace requires a supported POSIX VM")
    base = broker.protected(Path.home() / ".financial-privacy-claude-cloud",create=create)
    os.environ["XDG_CONFIG_HOME"] = str(base)
    return base


def cloud_input(path, base, *, pair=False):
    """No upload, symlinks, repository path, or read from another namespace."""
    p = Path(path)
    if not p.is_absolute() or p.resolve(strict=True) != p or not p.is_file():
        raise ValueError("use an existing regular file in the cloud workspace")
    roots = [base / "inputs"]
    if pair:
        roots += [base / "financial-privacy" / "jobs"]
    root = next((r for r in roots if p.is_relative_to(r)),None)
    if root is None:
        raise ValueError("outside the cloud workspace")
    d = p.parent
    while d != root.parent:
        broker.protected(d)
        d = d.parent
    return str(p)


def cloud_stage(args, base):
    # These commands are only for a user-authorized staging step, never the worker.
    if not args.accept_cloud_storage:
        raise ValueError("explicit cloud storage acknowledgement required")
    if args.action == "cloud-setup":
        broker.protected(base/"inputs",create=True)
        priv = base / "financial-privacy"
        if (priv/"identity.agekey").is_file() and (priv/"recipient.agepub").is_file():
            broker.read_regular(priv/"identity.agekey",broker.MAX_MSG,private=True)
            broker.read_regular(priv/"recipient.agepub",broker.MAX_MSG,private=True)
        else:
            from reversible_file import setup
            setup()
        return {"state":"CLOUD_READY"}
    if args.action == "cloud-stage-mask":
        path = cloud_input(args.source,base)
        exe = Path(broker.__file__).resolve()
        command = [str(exe),"stage-mask",path,"--layout",args.layout,"--address-policy",args.address_policy]
    else:
        path = cloud_input(args.result,base)
        pairs = [cloud_input(s,base,pair=True) for pair in args.pair for s in pair]
        if not 2 <= len(pairs) <= 32:
            raise ValueError("invalid file pairs")
        restore = args.action == "cloud-stage-restore"
        if restore and not args.confirm_cloud_restore:
            raise ValueError("separate restoration confirmation required")
        command = [str(Path(broker.__file__).resolve()),"stage-restore-result",path] if restore else [
            str(broker.ENGINE),"plan-result",path]
        for i in range(0,len(pairs),2):
            command += ["--pair",*pairs[i:i+2]]
        if restore:
            command += ["--approval-digest",args.approval_digest,"--confirm-local-restore"]
    proc = subprocess.run([sys.executable,*command],capture_output=True,timeout=90)
    if proc.returncode or len(proc.stdout)>broker.MAX_MSG:
        raise ValueError("cloud staging blocked")
    answer = json.loads(proc.stdout)
    if args.action == "cloud-plan-result":
        proof = answer.get("approval_digest","")
        if not isinstance(proof,str) or not re.fullmatch(r"[0-9a-f]{64}",proof):
            raise ValueError("result review incomplete")
        return {"state":"CLOUD_REVIEW_REQUIRED","approval_digest":proof}
    job = answer.get("job_id","")
    if not isinstance(job,str) or not broker.JOB.fullmatch(job) or answer.get("state")!="STAGED_LOCAL":
        raise ValueError("unexpected staging receipt")
    role = "mask" if args.action == "cloud-stage-mask" else "restore"
    cloud_record(broker.job_root(),role,job,record_approval=True)
    return {"state":"CLOUD_STAGED","job_id":job}


class SafeArgs(argparse.ArgumentParser):
    def error(self,message):
        # argparse's default error can echo an invalid argument (e.g. accidental PII).
        self.exit(2,"BLOCKED: invalid launcher arguments.\n")


def main():
    p = SafeArgs(description=__doc__)
    modes = p.add_subparsers(dest="action",required=True)
    g = modes.add_parser("gate")
    g.add_argument("role",choices=OPERATIONS)
    run = modes.add_parser("run")
    run.add_argument("role",choices=OPERATIONS)
    run.add_argument("scope",choices=SCOPES)
    run.add_argument("job")
    probe=modes.add_parser("cloud-hook-probe")
    probe.add_argument("probe_action",choices=("arm","status"))
    probe.add_argument("--accept-cloud-storage",action="store_true")
    for name in ("cloud-setup","cloud-stage-mask","cloud-plan-result","cloud-stage-restore"):
        q = modes.add_parser(name)
        q.add_argument("--accept-cloud-storage",action="store_true")
        if name == "cloud-stage-mask":
            q.add_argument("source")
            q.add_argument("--layout",choices=("auto","columns","pairs"),default="auto")
            q.add_argument("--address-policy",choices=broker.ADDRESS_POLICIES,default="mask")
        elif name != "cloud-setup":
            q.add_argument("result")
            q.add_argument("--pair",nargs=2,action="append",required=True)
            if name == "cloud-stage-restore":
                q.add_argument("--approval-digest",required=True)
                q.add_argument("--confirm-cloud-restore",action="store_true")
    a=p.parse_args()
    if a.action=="gate":
        return guard(a.role)
    cloud = a.action.startswith("cloud-") or (a.action=="run" and a.scope=="cloud")
    if not broker.WINDOWS:
        os.umask(0o077)
    phase = "validate"
    try:
        if a.action=="run" and not broker.JOB.fullmatch(a.job):
            raise ValueError("job identifier required")
        if cloud:
            if a.action!="run":
                print(CLOUD_WARNING,file=sys.stderr)
                if not a.accept_cloud_storage:
                    raise ValueError("cloud storage not accepted")
            phase = "cloud-scope"
            base = cloud_config(create=a.action=="cloud-setup")
        else:
            setup_scope("local")
        if a.action=="run":
            phase = "job-directory"
            root=broker.job_root()
            phase = "dispatch-ticket"
            consume(root,a.role,a.scope,a.job)
            phase = "cloud-approval"
            approved = cloud_record(root,a.role,a.job) if cloud else None
            phase = "execute"
            answer=broker.run_job(root,OPERATIONS[a.role],{"job_id":a.job},
                                  expected_record_sha256=approved)
            if cloud:
                answer={**answer,"storage":"CLOUD_VM","warning":CLOUD_WARNING}
                if answer["state"]=="RESTORED_LOCAL":
                    answer["state"]="RESTORED_IN_CLOUD_WORKSPACE"
            print(json.dumps(answer,separators=(",",":")))
            return 2 if answer["state"]=="BLOCKED" else (3 if answer["state"]=="BUSY" else 0)
        answer = cloud_probe(a.probe_action,base) if a.action=="cloud-hook-probe" else cloud_stage(a,base)
        print(json.dumps(answer,separators=(",",":")))
        return 0
    except Exception:
        print(json.dumps({"state":"BLOCKED",
                          **({"storage":"CLOUD_VM","warning":CLOUD_WARNING} if cloud or hosted_hint() else {}),
                          **({"reason":phase} if cloud and a.action=="run" else {})},
                         separators=(",",":")))
        return 2


if __name__=="__main__":
    sys.exit(main())
