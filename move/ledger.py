"""Branch an offline Aptos CLI simulation session at transaction boundaries."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

import stateright as sr


@dataclass(frozen=True)
class Call:
    sender: str
    function: str  # module::entry in the published package
    args: tuple[str, ...] = ()
    allowed_aborts: tuple[int, ...] = ()


@dataclass(frozen=True)
class State:
    history: tuple[str, ...]
    resources: tuple[str, ...]
    abort: int | None = None
    gas: int = 0

    def resource(self, index):
        """Read a detached JSON value. An absent resource returns None."""
        return json.loads(self.resources[index])


def _status(receipt, sender, module, allowed):
    if (not isinstance(receipt, dict) or receipt.get("sender") != sender[2:]
            or type(receipt.get("gas_used")) is not int):
        raise RuntimeError(f"invalid Aptos receipt: {receipt}")
    status = receipt.get("vm_status", "")
    if receipt.get("success") is True and status == "Executed successfully":
        return None
    match = re.fullmatch(r"Move abort in (0x[0-9a-f]+)::(\w+): (0x[0-9a-f]+)", status)
    if receipt.get("success") is False and match:
        address, name, code = match.groups()
        if ((int(address, 16), name) == module and int(code, 16) in allowed):
            return int(code, 16)
    raise RuntimeError(f"unexpected Aptos VM status: {status}")


@contextmanager
def ledger(package, actors, setup, actions, resources, depth):
    """Yield a model scoped to a temporary local genesis and fresh signers."""
    actors, actions, resources = tuple(actors), dict(actions), tuple(resources)
    if (type(depth) is not int or depth < 0 or not actions or
            any(not isinstance(k, str) or not k for k in actions)):
        raise ValueError("provide a nonnegative depth and nonempty action names")
    if ("publisher" not in actors or len(set(actors)) != len(actors) or
            any(not re.fullmatch("[a-z][a-z0-9_]*", a) for a in actors)):
        raise ValueError("expected unique account names including publisher")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        base = root / "genesis"
        src = Path(package).resolve()
        shutil.copy(src / "Move.toml", root)
        shutil.copytree(src / "sources", root / "sources")
        addresses = {}

        def cli(*args):
            result = subprocess.run(["aptos", *args], cwd=root, text=True,
                                    capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
            if result.returncode:
                raise RuntimeError((result.stderr + result.stdout)[-2000:])
            # Publishing prints build progress before the final JSON object.
            start = re.search(r'(?m)^\{\s*"Result"\s*:', result.stdout)
            if not start:
                raise RuntimeError("no Aptos result")
            return json.loads(result.stdout[start.start():])["Result"]

        cli("move", "sim", "init", "--path", base)
        for actor in actors:
            cli("key", "generate", "--output-file", actor + ".key", "--assume-yes")
            public = (root / (actor + ".key.pub")).read_text().strip()
            # Aptos single Ed25519 account address, with scheme byte zero.
            addresses[actor] = "0x" + hashlib.sha3_256(bytes.fromhex(public) + b"\0").hexdigest()
            cli("move", "sim", "fund", "--session", base, "--account", addresses[actor],
                "--amount", "1000000000")
        publisher = addresses["publisher"]
        publish = cli("move", "publish", "--session", base, "--private-key-file",
                      "publisher.key", "--named-addresses", "publisher=" + publisher, "--assume-yes")
        _status(publish, publisher, None, ())

        def execute(world, call):
            sender = addresses[call.sender]
            if any(not re.match(r"^[a-zA-Z0-9_]+:", arg) for arg in call.args):
                raise ValueError("expected Aptos type:value arguments")
            typed = ["address:" + addresses[a[9:]] if a.startswith("address:@") else a
                     for a in call.args]
            args = ["--args", *typed] if typed else []
            result = cli("move", "run", "--session", world, "--private-key-file",
                         call.sender + ".key", "--function-id", publisher + "::" + call.function,
                         "--assume-yes", *args)
            module = (int(publisher, 16), call.function.split("::")[0])
            abort = _status(result, sender, module, call.allowed_aborts)
            return abort, result["gas_used"]

        def observe(world, history, abort=None, gas=0):
            values = []
            for actor, name in resources:
                data = cli("move", "sim", "view-resource", "--session", world,
                           "--account", addresses[actor], "--resource", publisher + "::" + name)
                values.append(json.dumps(data, sort_keys=True))
            return State(history, tuple(values), abort, gas)

        for call in setup:
            if execute(base, call)[0] is not None:
                raise RuntimeError("aborted setup transaction")
        initial = observe(base, ())
        snapshots = {initial: base}

        def successors(state):
            if len(state.history) >= depth:
                return
            for action, call in actions.items():
                # Always execute the transaction, including during trace replay.
                path = root / str(len(snapshots))
                shutil.copytree(snapshots[state], path)
                target = observe(path, state.history + (action,), *execute(path, call))
                if target in snapshots or len(target.history) == depth:
                    shutil.rmtree(path)
                else:
                    snapshots[target] = path
                yield action, target

        yield sr.Model([initial], successors)
