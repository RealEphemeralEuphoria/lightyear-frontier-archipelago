#!/usr/bin/env python3
"""Install or undo the experimental Proton UE4SS bridges for a prepared slot.

This does not validate seed beatability. Run setup_gate.py first and close the
game before changing UE4SS files. Backups stay inside this project.
"""
import datetime,hashlib,json,os,pathlib,re,shutil,sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
def _default_game_root():
    if sys.platform=='win32':
        candidates=[]
        for env in ('ProgramFiles(x86)','ProgramFiles'):
            base=os.environ.get(env)
            if base:candidates.append(pathlib.Path(base)/'Steam/steamapps/common/Lightyear Frontier')
        local=os.environ.get('LOCALAPPDATA')
        if local:candidates.append(pathlib.Path(local)/'Steam/steamapps/common/Lightyear Frontier')
        for candidate in candidates:
            if candidate.exists():return candidate
        return candidates[0] if candidates else pathlib.Path('C:/Program Files (x86)/Steam/steamapps/common/Lightyear Frontier')
    return pathlib.Path.home()/'.local/share/Steam/steamapps/common/Lightyear Frontier'
DEFAULT_GAME=_default_game_root()
ORIGINAL_LUA_ROOT=r'Z:\\home\\ellise\\workspace\\lightyear-archipelago'
BASE=('LightyearAPIdentity','LightyearAPConstructBridge')
OPTIONAL={'upgrades':'LightyearAPUpgradeBridge','recipes':'LightyearAPRecipeBridge',
          'resources':'LightyearAPResourceBridge',
          'auto_save':'LightyearAPSaveTest','quest_events':'LightyearAPQuestObserver',
          'research_events':'LightyearAPResearchObserver',
          'launcher':'LightyearAPLauncher','overlay':'LightyearAPOverlay'}

def digest(data):return hashlib.sha256(data).hexdigest()

def _game_running(game_root):
    if sys.platform=='win32':
        try:
            sys.path.insert(0,str(ROOT/'client'))
            from game_process import game_process_running
            return game_process_running()
        except Exception:
            return False
    root=game_root.resolve()
    for proc in pathlib.Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            if (proc/'cwd').resolve()!=root:continue
            if b'FarMech-Win64-Shipping.exe' in (proc/'cmdline').read_bytes():return True
        except (OSError,PermissionError):continue
    return False

def _entries(text,name):
    pattern=re.compile(r'^[ \t]*'+re.escape(name)+r'[ \t]*:[ \t]*([01])[ \t]*$',re.MULTILINE)
    return list(pattern.finditer(text))

def _set_entry(text,name,value):
    found=_entries(text,name)
    if len(found)>1:raise ValueError('Duplicate mods.txt entries for '+name)
    if found:
        match=found[0]
        return text[:match.start()]+name+' : '+str(value)+text[match.end():]
    return text.rstrip()+'\n'+name+' : '+str(value)+'\n'

def _remove_entry(text,name):
    pattern=re.compile(r'^[ \t]*'+re.escape(name)+r'[ \t]*:[ \t]*[01][ \t]*$',re.MULTILINE)
    return pattern.sub('',text,count=1)

def _lua_escape(value):
    return value.replace('\\','\\\\').replace('"','\\"').replace('\n','\\n').replace('\r','\\r')

def _wine_path(path, *, shorten=False):
    raw='Z:'+str(path).replace('/','\\')
    if shorten and ' ' in raw:
        try:
            import subprocess
            env=os.environ.copy()
            prefix=pathlib.Path.home()/'.steam/steam/steamapps/compatdata/1677110/pfx'
            if prefix.exists():env.setdefault('WINEPREFIX',str(prefix))
            result=subprocess.run(['winepath','-s',raw],capture_output=True,text=True,timeout=2,env=env)
            short=result.stdout.strip()
            if result.returncode==0 and short and ' ' not in short:return short
        except (OSError,subprocess.SubprocessError):
            pass
    return raw

def _sidecar_python(root):
    candidates=[]
    if sys.platform=='win32':
        candidates.extend([
            root/'runtime/windows-x64/python/pythonw.exe',
            root/'dist/runtime/windows-x64/python/pythonw.exe',
            root/'runtime/windows-x64/python/python.exe',
            root/'dist/runtime/windows-x64/python/python.exe',
            root/'.venv/Scripts/pythonw.exe',
            pathlib.Path(sys.executable).with_name('pythonw.exe'),
            pathlib.Path(sys.executable),
        ])
    else:
        candidates.extend([
            root/'runtime/linux-x64/python/bin/python3',
            root/'dist/runtime/linux-x64/python/bin/python3',
            root/'.venv/bin/python',
            pathlib.Path(sys.executable),
        ])
    for candidate in candidates:
        if candidate.is_file():return candidate
    return candidates[-1]

def _launch_command(root):
    python=_sidecar_python(root.resolve())
    script=root.resolve()/'client/sidecar_main.py'
    if sys.platform=='win32':
        return f'start "" /B "{python}" -I "{script}" --from-game'
    launcher=root.resolve()/'scripts/launch_sidecar.sh'
    command=_wine_path(launcher, shorten=True)
    if any(ch in command for ch in ' \t'):
        return f'"{command}"'
    return command

def _render(source,root):
    path=str(root.resolve())
    if any(ch in path for ch in ('"',"'",'\n','\r')):raise ValueError('Project path contains unsupported characters')
    if sys.platform!='win32' and '\\' in path:raise ValueError('Project path contains unsupported characters')
    text=source.read_text(encoding='utf8')
    has_root=ORIGINAL_LUA_ROOT in text
    has_command='__LAUNCH_COMMAND__' in text
    if not has_root and not has_command:raise ValueError('Expected project path missing in '+str(source))
    if has_root:
        lua_root=_lua_escape(path if sys.platform=='win32' else 'Z:'+path.replace('/', '\\'))
        text=text.replace(ORIGINAL_LUA_ROOT,lua_root)
    if has_command:
        text=text.replace('__LAUNCH_COMMAND__',_lua_escape(_launch_command(root)))
    return text.encode('utf8')

def infer_options(project_root):
    return {'upgrades':True,'recipes':True,'resources':True,
            'auto_save':True,'quest_events':True,'research_events':True,
            'launcher':(project_root/'Mods/LightyearAPLauncher/Scripts/main.lua').is_file(),
            'overlay':(project_root/'Mods/LightyearAPOverlay/Scripts/main.lua').is_file()}

def install(game_root,project_root,options):
    game_root=game_root.resolve();project_root=project_root.resolve()
    mods=game_root/'FarMech/Binaries/Win64/ue4ss/Mods';cfg=mods/'mods.txt'
    if not (game_root/'FarMech/Binaries/Win64/dwmapi.dll').is_file() or not cfg.is_file():raise ValueError('UE4SS installation not found')
    if _game_running(game_root):raise ValueError('Close Lightyear Frontier before installing the bridge')
    names=list(BASE)+[name for option,name in OPTIONAL.items() if options.get(option)]
    managed=list(BASE)+list(OPTIONAL.values())
    for directory,name in [('construct-bridge','grant.request'),('upgrade-bridge','grant.request'),('recipe-bridge','grant.request'),('resource-bridge','grant.request'),('resource-bridge','grant.blocked'),('save-test','request.tsv')]:
        if (project_root/'data/runtime'/directory/name).exists():raise ValueError('Pending request must be resolved first: '+directory+'/'+name)
    original=cfg.read_text(encoding='utf8');updated=original;entries={};files=[]
    enabled_tests=re.findall(r'^[ \t]*(LightyearAP[A-Za-z0-9_]*Test)[ \t]*:[ \t]*1[ \t]*$',original,re.MULTILINE)
    conflicts=[name for name in enabled_tests if name not in managed]
    if conflicts:raise ValueError('Disable active disposable test mods first: '+', '.join(conflicts))
    for name in managed:
        found=_entries(original,name)
        if len(found)>1:raise ValueError('Duplicate mods.txt entries for '+name)
        entries[name]=int(found[0].group(1)) if found else None
        updated=_set_entry(updated,name,int(name in names))
        if name not in names:continue
        source=project_root/'Mods'/name/'Scripts/main.lua';dest=mods/name/'Scripts/main.lua'
        data=_render(source,project_root);files.append((name,dest,data))
    backups=project_root/'data/install-backup/bridge-installs';backups.mkdir(parents=True,exist_ok=True)
    directory=backups/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');directory.mkdir()
    manifest={'game_root':str(game_root),'project_root':str(project_root),'entries':entries,
              'enabled':{name:int(name in names) for name in managed},'files':[]}
    for name,dest,data in files:
        existed=dest.exists();backup=None
        if existed:
            backup=name+'.lua';shutil.copy2(dest,directory/backup)
        manifest['files'].append({'name':name,'destination':str(dest),'backup':backup,'installed_sha256':digest(data)})
    (directory/'mods-before.txt').write_text(original,encoding='utf8')
    (directory/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
    try:
        for _,dest,data in files:dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        cfg.write_text(updated,encoding='utf8')
    except Exception:
        for entry in manifest['files']:
            dest=pathlib.Path(entry['destination']);backup=entry['backup']
            if backup:shutil.copy2(directory/backup,dest)
            elif dest.exists():dest.unlink()
        cfg.write_text(original,encoding='utf8')
        raise
    return directory/'manifest.json'

def undo(manifest_path,project_root):
    manifest_path=manifest_path.resolve();project_root=project_root.resolve()
    if not manifest_path.is_relative_to(project_root/'data/install-backup/bridge-installs'):raise ValueError('Manifest must be inside project bridge backups')
    obj=json.loads(manifest_path.read_text());game=pathlib.Path(obj['game_root']).resolve()
    if obj['project_root']!=str(project_root):raise ValueError('Manifest belongs to another project path')
    if _game_running(game):raise ValueError('Close Lightyear Frontier before undoing the bridge')
    mods=game/'FarMech/Binaries/Win64/ue4ss/Mods';cfg=mods/'mods.txt';text=cfg.read_text(encoding='utf8')
    for entry in obj['files']:
        name=entry['name'];dest=pathlib.Path(entry['destination'])
        if dest!=mods/name/'Scripts/main.lua' or not dest.is_file() or digest(dest.read_bytes())!=entry['installed_sha256']:raise ValueError('Installed script changed; inspect before undoing: '+name)
        backup=entry['backup']
        if backup and not (manifest_path.parent/backup).is_file():raise ValueError('Missing backup for '+name)
    for name,value in obj['enabled'].items():
        found=_entries(text,name)
        if len(found)!=1 or int(found[0].group(1))!=value:raise ValueError('Managed mods.txt entry changed; inspect before undoing: '+name)
    for entry in obj['files']:
        name=entry['name'];dest=pathlib.Path(entry['destination']);backup=entry['backup']
        if backup:shutil.copy2(manifest_path.parent/backup,dest)
        else:
            dest.unlink()
            for directory in (dest.parent,dest.parent.parent):
                try:directory.rmdir()
                except OSError:pass
    for name,value in obj['entries'].items():
        text=_remove_entry(text,name) if value is None else _set_entry(text,name,value)
    cfg.write_text(text,encoding='utf8')
