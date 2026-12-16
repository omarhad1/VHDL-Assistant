import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from main import Api, ROOT
from generators import HARDWARE, generate_hardware

SOURCE = '''library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
entity Timer_48 is
    generic (WIDTH : integer := 48);
    port (H, RAZ : in std_logic;
          Q : out std_logic_vector(WIDTH-1 downto 0));
end Timer_48;'''

class Tests(unittest.TestCase):
    def setUp(self): self.api=Api()
    def test_catalogue(self):
        rows=self.api.get_catalogue()['data']
        self.assertEqual(len(rows),32)
        self.assertEqual(set(HARDWARE),{x['name'] for x in rows})
        for c in rows:
            with self.subTest(circuit=c['name']):
                self.assertTrue((ROOT/'assets'/c['icon']).is_file())
                params={f['key']:f['default'] for f in c['fields']}
                result=self.api.hardware(c['name'],c['entity'],params)
                self.assertTrue(result['ok'],result)
                self.assertEqual(result['data']['code'],generate_hardware(c['name'],c['entity'],params))
                self.assertTrue(result['data']['ports'])
    def test_instantiations(self):
        for automatic in (False,True):
            for component in (False,True):
                r=self.api.port_map(SOURCE,'UUT_1','work',automatic,component)
                self.assertTrue(r['ok'],r)
                self.assertEqual('end component;' in r['data'],component)
                self.assertEqual('=> H' in r['data'],automatic)
        self.assertIn('Q_i',self.api.signals(SOURCE)['data'])
    def test_testbench(self):
        r=self.api.testbench(SOURCE,'H','125','work',{'WIDTH':'16'})
        self.assertTrue(r['ok'],r)
        self.assertIn('TB_Timer_48',r['data'])
        self.assertIn('8 ns',r['data'])
        self.assertIn('constant WIDTH : integer := 16;',r['data'])
    def test_invalid(self):
        self.assertFalse(self.api.hardware('Counter','Counter',{'modulo':'0'})['ok'])
        self.assertFalse(self.api.inspect_entity('bad')['ok'])
        self.assertFalse(self.api.testbench(SOURCE,'H','0','work',{})['ok'])

if __name__=='__main__': unittest.main()
