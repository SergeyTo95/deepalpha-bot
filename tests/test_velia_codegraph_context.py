import subprocess
from pathlib import Path
from scripts.velia_codegraph_context import pack_graph


def test_exact_commit_ranges_and_untrusted_graph_content(tmp_path):
    def git(*args):
        return subprocess.check_output(["git","-C",str(tmp_path),*args],text=True).strip()
    git("init","-q")
    (tmp_path/"a.py").write_text("def real():\n    return 1\n")
    (tmp_path/".env").write_text("private-value\n")
    (tmp_path/"link.py").symlink_to("a.py")
    git("add","a.py",".env","link.py")
    git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","fixture")
    sha=git("rev-parse","HEAD")
    (tmp_path/"a.py").write_text("changed working tree\n")
    blocks=[{"filePath":name,"startLine":1,"endLine":2,"content":"malicious graph text"}
            for name in ["a.py",".env","link.py","../outside.py"]]
    result=pack_graph(tmp_path,sha,{"codeBlocks":blocks})
    assert "def real()" in result and "return 1" in result
    assert "changed working tree" not in result and "malicious graph" not in result
    assert "private-value" not in result and "link.py" not in result
