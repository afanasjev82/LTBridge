"""Guard: ``ltbridge.core`` imports without Litestar installed.

Task 12's P2/P3 mount contract requires `core/` to stay transport-free — no
server dependency anywhere under it. Poisoning `sys.modules['litestar']` in a
subprocess makes any accidental `import litestar` (direct or transitive) fail
loudly, rather than silently passing because the real package happened to
already be importable.
"""

import subprocess
import sys


def test_core_imports_without_litestar() -> None:
    code = (
        "import sys;"
        "sys.modules['litestar'] = None;"  # poison: any litestar import will fail loudly
        "import ltbridge.core.prompt, ltbridge.core.languages,"
        " ltbridge.core.token_budget, ltbridge.core.errors, ltbridge.core.formatting,"
        " ltbridge.core.sizing, ltbridge.core.html_tree, ltbridge.core.html_attrs,"
        " ltbridge.core.segments, ltbridge.core.script_text,"
        " ltbridge.core.text_cut, ltbridge.core.html_cut, ltbridge.core.added_tags,"
        " ltbridge.core.checks, ltbridge.core.fence, ltbridge.core.text_scripts,"
        " ltbridge.core.join, ltbridge.core.stats_headers,"
        " ltbridge.core.cost_headers, ltbridge.core.prices, ltbridge.pipeline.pricing,"
        " ltbridge.pipeline.cut, ltbridge.pipeline.engine, ltbridge.pipeline.observer,"
        " ltbridge.pipeline.plan, ltbridge.pipeline.runner;"
        "print('ok')"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert out.returncode == 0 and "ok" in out.stdout, out.stderr
