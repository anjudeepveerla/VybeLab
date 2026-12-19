// VybeLab Python runner.
// Runs student code with Pyodide (Python compiled to WebAssembly) inside this browser, in a worker,
// so it never touches the server and a stuck loop can be stopped by ending the worker.
//
// input() never blocks: when the program asks for input that hasn't been typed yet, the run stops
// with status "input". The page shows a box, then runs the cell again from the top with the answers
// typed so far, the same way a student would re-run a notebook cell.
import { loadPyodide } from "/pyodide/pyodide.mjs";

const OUTPUT_LIMIT = 200000;   // characters per run
let current = null;            // { id, chars, cut }

const SETUP = String.raw`
import ast, builtins, linecache, sys, traceback

class _VLNeedInput(BaseException):
    pass

_vl_queue = []

def _vl_input(prompt=""):
    prompt = str(prompt)
    sys.stdout.write(prompt)
    if not _vl_queue:
        sys.stdout.flush()
        raise _VLNeedInput(prompt)
    value = _vl_queue.pop(0)
    sys.stdout.write(value + "\n")
    return value

builtins.input = _vl_input

def _vl_traceback(e, label):
    if isinstance(e, SyntaxError):
        return [line.rstrip("\n") for line in traceback.format_exception_only(type(e), e)]
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == label]
    lines = ["Traceback (most recent call last):"] if frames else []
    lines += [line.rstrip("\n") for line in traceback.format_list(frames)]
    lines += [line.rstrip("\n") for line in traceback.format_exception_only(type(e), e)]
    return lines

def _vl_run(code, inputs, label):
    _vl_queue[:] = [str(x) for x in inputs]
    linecache.cache[label] = (len(code), None, code.splitlines(True), label)
    namespace = {"__name__": "__main__", "__builtins__": builtins}
    try:
        tree = ast.parse(code, filename=label, mode="exec")
        last = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last = ast.Expression(tree.body.pop().value)
        exec(compile(tree, label, "exec"), namespace)
        value = eval(compile(last, label, "eval"), namespace) if last is not None else None
    except _VLNeedInput as e:
        return {"status": "input", "prompt": str(e)}
    except SystemExit as e:
        if e.code in (None, 0):
            return {"status": "ok", "result": None}
        return {"status": "error", "ename": "SystemExit", "evalue": str(e.code), "traceback": ["SystemExit: " + str(e.code)]}
    except BaseException as e:
        return {"status": "error", "ename": type(e).__name__, "evalue": str(e), "traceback": _vl_traceback(e, label)}
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
    return {"status": "ok", "result": None if value is None else repr(value)}
`;

function stream(name) {
  const decoder = new TextDecoder();
  return {
    write(buf) {
      if (!current || current.cut) return buf.length;   // discard: nobody is listening, or the limit was hit
      const text = decoder.decode(buf, { stream: true });
      current.chars += text.length;
      if (current.chars > OUTPUT_LIMIT) {
        current.cut = true;
        postMessage({ type: "out", id: current.id, name: "stderr", text: "\n[Output stopped: more than 200,000 characters. Check for a loop that prints forever.]\n" });
        throw new Error("VybeLab output limit reached");   // raised once inside the student's print(), ending the loop
      }
      postMessage({ type: "out", id: current.id, name, text });
      return buf.length;
    },
  };
}

const ready = (async () => {
  const py = await loadPyodide({ indexURL: "/pyodide/" });
  py.setStdout(stream("stdout"));
  py.setStderr(stream("stderr"));
  py.runPython(SETUP);
  const info = py.runPython("import sys; sys.version.split()[0]");
  postMessage({ type: "ready", python: info });
  return py;
})();
ready.catch(e => postMessage({ type: "fatal", error: String((e && e.message) || e) }));

onmessage = async ({ data }) => {
  if (data.type !== "run") return;
  const py = await ready;
  // Drop anything an earlier run left in Python's output buffers (writes are discarded while current is null).
  current = null;
  try { py.runPython("import sys\nfor _s in (sys.stdout, sys.stderr):\n    try:\n        _s.flush()\n    except Exception:\n        pass"); } catch (e) {}
  current = { id: data.id, chars: 0, cut: false };
  let result;
  try {
    const run = py.globals.get("_vl_run");
    const proxy = run(String(data.code), py.toPy((data.inputs || []).map(String)), String(data.label));
    result = proxy.toJs({ dict_converter: Object.fromEntries });
    proxy.destroy();
    run.destroy();
  } catch (e) {
    result = { status: "error", ename: "Error", evalue: String((e && e.message) || e), traceback: [] };
  }
  if (current.cut) result = { status: "error", ename: "OutputLimit", evalue: "Too much output", traceback: [] };
  postMessage(Object.assign({ type: "done", id: data.id }, result));
  current = null;
};
