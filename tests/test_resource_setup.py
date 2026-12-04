import pathlib,shutil,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from install_experimental_bridge import infer_options,install,undo

class ResourceSetupTest(unittest.TestCase):
    def test_install_and_undo_world_bound_resource_bridge(self):
        runtime=ROOT/'data/runtime';runtime.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='resource-install-',dir=runtime) as tmp:
            d=pathlib.Path(tmp);project=d/'project';game=d/'game'
            for name in ('LightyearAPIdentity','LightyearAPConstructBridge','LightyearAPResourceBridge'):
                src=ROOT/'Mods'/name/'Scripts/main.lua';dst=project/'Mods'/name/'Scripts/main.lua'
                dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
            for name in ('construct-bridge','resource-bridge'):
                gate=project/'data/runtime'/name/'gate.tsv';gate.parent.mkdir(parents=True,exist_ok=True);gate.write_text('world\ttest-world\n')
            binary=game/'FarMech/Binaries/Win64';mods=binary/'ue4ss/Mods';mods.mkdir(parents=True);(binary/'dwmapi.dll').write_bytes(b'test')
            cfg=mods/'mods.txt';cfg.write_text('Unrelated : 1\n')
            options=infer_options(project,manual_save=True,no_quest_events=True,no_research_events=True)
            self.assertTrue(options['resources'])
            manifest=install(game,project,options)
            script=mods/'LightyearAPResourceBridge/Scripts/main.lua'
            self.assertTrue(script.is_file());self.assertIn('LightyearAPResourceBridge : 1',cfg.read_text())
            undo(manifest,project)
            self.assertFalse(script.exists());self.assertNotIn('LightyearAPResourceBridge',cfg.read_text())

if __name__=='__main__':unittest.main()
