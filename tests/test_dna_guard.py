import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "chyi_ty" / "template" / ".claude" / "hooks" / "block_dna.py"


def run(**tool_input):
    payload = json.dumps({"tool_input": tool_input, "cwd": "/repo"})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True).returncode


class DnaGuard(unittest.TestCase):
    def test_blocks_dna(self):
        self.assertEqual(run(file_path="/repo/data/dna/matches.csv"), 2)
        self.assertEqual(run(path="/repo/data/dna"), 2)
        self.assertEqual(run(command="cat data/dna/autoclusters/*.csv"), 2)
        self.assertEqual(run(command="cd data && head dna/x.csv"), 2)
        self.assertEqual(run(paths=["~/Downloads/A AutoClusters - MH-1.csv"]), 2)

    def test_blocks_windows_paths(self):
        self.assertEqual(run(file_path=r"C:\tree\data\dna\matches.csv"), 2)
        self.assertEqual(run(path=r"C:\tree\data\DNA"), 2)
        self.assertEqual(run(command=r"type data\dna\matches.csv"), 2)

    def test_allows_the_rest(self):
        self.assertEqual(run(file_path="/repo/People/Марко Прикладенко.md"), 0)
        self.assertEqual(run(command="chyi-ty check"), 0)
        self.assertEqual(run(file_path="/repo/Search Log.md", new_string="see data/dna/"), 0)


if __name__ == "__main__":
    unittest.main()
