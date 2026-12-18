import os
import subprocess
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPolarsCompativel(unittest.TestCase):
    def test_usa_runtime_compat_sem_avx2(self):
        """PCs sem AVX2 (ex.: i7-3770) travam com o Polars padrao: o runtime 'compat' tem que ser o carregado."""
        cod = ("import polars, polars._plr as p;print(p.__name__);"
               "import demoparser2;print(polars.DataFrame({'a':[1,2]}).select(polars.col('a').sum()).item())")
        r = subprocess.run([sys.executable, "-W", "error::RuntimeWarning", "-c", cod], capture_output=True, text=True, cwd=RAIZ)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("compat", r.stdout)
        self.assertTrue(r.stdout.strip().endswith("3"))


if __name__ == "__main__":
    unittest.main()
