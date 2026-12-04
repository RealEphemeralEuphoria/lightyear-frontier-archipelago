"""Read-only Lightyear save snapshot for the experimental bridge.

Uses the bundled read-only parser. This reads a completed on-disk save;
it cannot say whether a just-requested unlock has been saved yet.
"""
import importlib.util,os,pathlib,struct,zlib
from dataclasses import dataclass,field
from quest_state import active_quests
from resource_receipts import complete_receipts

class SaveSnapshotError(RuntimeError): pass

@dataclass(frozen=True)
class SaveState:
    world_id: str
    constructs: frozenset
    discoveries: frozenset
    milestones: frozenset
    delivery_tiers: dict = field(default_factory=dict)
    active_quests: dict = field(default_factory=dict)
    chips: frozenset = frozenset()
    modules: frozenset = frozenset()
    recipes: frozenset = frozenset()
    completed_quests: dict = field(default_factory=dict)
    artifacts: frozenset = frozenset()
    healthy_regions: frozenset = frozenset()
    resource_receipts: frozenset = frozenset()

def _healthy_regions(data,reader):
    marker=reader.wstr('WorldRegionTrashCleared')+reader.wstr('MapProperty')
    if data.find(marker)<0:return frozenset()
    offset=reader.top_prop(data,'WorldRegionTrashCleared');_,pos=reader.rstr(data,offset)
    kind,size_offset,payload,extra=reader.prop_head(data,pos)
    size=struct.unpack_from('<q',data,size_offset)[0];end=payload+size
    if kind!='MapProperty' or extra!=('StructProperty','StructProperty') or size<8 or end>len(data):raise ValueError('invalid region map')
    removed,count=struct.unpack_from('<ii',data,payload)
    if removed!=0 or count<0 or count>10000:raise ValueError('unsupported region map header')
    position=payload+8;healthy=set();seen=set()
    for _ in range(count):
        key=None;status=None
        for which in ('key','value'):
            while True:
                name,after=reader.rstr(data,position)
                if name=='None':position=after;break
                typ,sz,start,_=reader.prop_head(data,after);length=struct.unpack_from('<q',data,sz)[0];limit=start+length
                if length<0 or limit>end:raise ValueError('invalid region field bounds')
                if which=='key' and name=='TagName':
                    if typ!='NameProperty' or key is not None:raise ValueError('invalid region tag')
                    key,after_value=reader.rstr(data,start)
                    if after_value!=limit:raise ValueError('invalid region tag length')
                elif which=='value' and name.startswith('IsHealthy_'):
                    if typ!='BoolProperty' or length!=0 or status is not None or data[start-2] not in (0,1):raise ValueError('invalid region health')
                    status=bool(data[start-2])
                position=limit
        if not key or key in seen or status is None:raise ValueError('invalid or duplicate region entry')
        seen.add(key)
        if status:healthy.add(key)
    if position!=end:raise ValueError('invalid region map length')
    return frozenset(healthy)

def _delivery_tiers(data, reader):
    offsets=reader.find_arrays(data,'ResourceStates')
    if not offsets: return {}
    if len(offsets)!=1: raise ValueError('ambiguous delivery resource state')
    _, entries=reader.struct_array(data,offsets[0]);result={}
    for start,end in entries:
        values={};pos=start
        while pos<end:
            name,after_name=reader.rstr(data,pos)
            if name=='None': break
            kind,size_offset,payload,_=reader.prop_head(data,after_name)
            size=struct.unpack_from('<q',data,size_offset)[0]
            if size<0 or payload+size>end: raise ValueError('invalid delivery property bounds')
            if name in ('GroupKey','Tier'):
                if name in values: raise ValueError('duplicate delivery field')
                if name=='GroupKey' and kind=='NameProperty':values[name]=reader.rstr(data,payload)[0]
                elif name=='Tier' and kind=='IntProperty' and size==4:values[name]=struct.unpack_from('<i',data,payload)[0]
                else:raise ValueError('unexpected delivery field type')
            pos=payload+size
        group=values.get('GroupKey');tier=values.get('Tier')
        if not isinstance(group,str) or not group or not isinstance(tier,int) or tier<0 or group in result:
            raise ValueError('invalid delivery group or tier')
        result[group]=tier
    return result

def _optional_name_array(data, reader, name):
    # Early saves can omit an empty milestone array entirely.
    offsets=reader.find_arrays(data,name)
    if not offsets:return frozenset()
    if len(offsets)!=1:raise ValueError('ambiguous '+name)
    return frozenset(reader.name_array(data,name)['names'])

def _resource_receipts(data, reader):
    names=[]
    for offset in reader.find_arrays(data,'ShownOneTimeTooltips'):
        _,after=reader.rstr(data,offset)
        kind,size_offset,payload,extra=reader.prop_head(data,after)
        size=struct.unpack_from('<q',data,size_offset)[0];end=payload+size
        if kind!='ArrayProperty' or extra!='NameProperty' or size<4 or end>len(data):raise ValueError('invalid tooltip array')
        count=struct.unpack_from('<i',data,payload)[0];pos=payload+4
        if count<0 or count>100000:raise ValueError('invalid tooltip count')
        for _ in range(count):
            name,pos=reader.rstr(data,pos)
            if pos>end:raise ValueError('invalid tooltip name')
            names.append(name)
        if pos!=end:raise ValueError('invalid tooltip array size')
    return complete_receipts(names)

def _completed_quests(data,reader):
    result={}
    for scope,name in (('shared','CompletedSharedQuests'),('personal','CompletedPersonalQuests')):
        groups=[]
        for offset in reader.find_arrays(data,name):
            _,after=reader.rstr(data,offset)
            kind,size_offset,payload,extra=reader.prop_head(data,after)
            size=struct.unpack_from('<q',data,size_offset)[0];end=payload+size
            if kind!='ArrayProperty' or extra!='NameProperty' or size<4 or end>len(data):raise ValueError('invalid completed quest array')
            count=struct.unpack_from('<i',data,payload)[0];position=payload+4;names=[]
            if count<0:raise ValueError('invalid completed quest count')
            for _ in range(count):
                value,position=reader.rstr(data,position)
                if not value or position>end:raise ValueError('invalid completed quest name')
                names.append(value)
            if position!=end or len(names)!=len(set(names)):raise ValueError('invalid completed quest payload')
            groups.append(frozenset(names))
        result[scope]=groups
    return result

def _artifact_ids(data,reader):
    """Read CollectedArtifacts FRegionStat entries (game build 1.0.2540)."""
    offsets=reader.find_arrays(data,'CollectedArtifacts')
    if not offsets:return frozenset()
    if len(offsets)!=1:raise ValueError('ambiguous CollectedArtifacts array')
    _,entries=reader.struct_array(data,offsets[0]);result=set()
    for start,end in entries:
        fields={};position=start
        while position<end:
            name,after=reader.rstr(data,position)
            if name=='None':break
            kind,size_offset,payload,extra=reader.prop_head(data,after)
            size=struct.unpack_from('<q',data,size_offset)[0];limit=payload+size
            if size<0 or limit>end:raise ValueError('invalid artifact property bounds')
            if name.startswith('RegionTag_'):
                if 'region' in fields or kind!='StructProperty' or extra!='GameplayTag':raise ValueError('invalid artifact region')
                nested,after_nested=reader.rstr(data,payload)
                nested_kind,nested_size,nested_payload,_=reader.prop_head(data,after_nested)
                length=struct.unpack_from('<q',data,nested_size)[0]
                if nested!='TagName' or nested_kind!='NameProperty' or length<0 or nested_payload+length>limit:raise ValueError('invalid artifact tag')
                region,region_end=reader.rstr(data,nested_payload)
                if region_end!=nested_payload+length:raise ValueError('invalid artifact tag bounds')
                terminator,tail=reader.rstr(data,region_end)
                if terminator!='None' or tail!=limit:raise ValueError('invalid artifact tag terminator')
                fields['region']=region
            elif name.startswith('Value_'):
                if 'value' in fields or kind!='IntProperty' or size!=4:raise ValueError('invalid artifact value')
                fields['value']=struct.unpack_from('<i',data,payload)[0]
            position=limit
        region=fields.get('region');value=fields.get('value')
        if not isinstance(region,str) or not region or region=='None' or not isinstance(value,int):raise ValueError('incomplete artifact ID')
        result.add((region,value))
    return frozenset(result)

def read_state(path, *, reader_path=None):
    path=pathlib.Path(path)
    reader_path=pathlib.Path(reader_path or pathlib.Path(__file__).with_name('save_reader.py'))
    spec=importlib.util.spec_from_file_location('lightyear_save_reader',reader_path)
    if spec is None or spec.loader is None:raise SaveSnapshotError('save reader unavailable')
    reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
    with path.open('rb') as f:
        before=os.fstat(f.fileno());raw=f.read();after=os.fstat(f.fileno())
    current=path.stat()
    def key(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    if key(before)!=key(after) or key(after)!=key(current):raise SaveSnapshotError('save changed during read; retry')
    try:
        if len(raw)<20:raise ValueError('short header')
        magic,version,uncompressed,compressed=struct.unpack_from('<8sIII',raw)
        if magic!=b'!hceMraF' or version!=1 or compressed!=len(raw)-20:raise ValueError('invalid save header')
        data=zlib.decompress(raw[20:])
        if len(data)!=uncompressed or not data.startswith(b'GVAS'):raise ValueError('invalid decompressed save')
        offset=reader.top_prop(data,'WorldId');_,pos=reader.rstr(data,offset)
        kind,_,start,_=reader.prop_head(data,pos)
        if kind!='StrProperty':raise ValueError('invalid world ID type')
        world,_=reader.rstr(data,start)
        if not world:raise ValueError('empty world ID')
        return SaveState(world,frozenset(reader.name_array(data,'AcquiredConstructBlueprints')['names']),
                         frozenset(reader.name_array(data,'DiscoveredItems')['names']),
                         _optional_name_array(data,reader,'UnlockedMilestones'),_delivery_tiers(data,reader),active_quests(data,reader),
                         _optional_name_array(data,reader,'UnlockedChips'),_optional_name_array(data,reader,'UnlockedModules'),
                         _optional_name_array(data,reader,'AcquiredRecipes'),_completed_quests(data,reader),_artifact_ids(data,reader),_healthy_regions(data,reader),_resource_receipts(data,reader))
    except (AssertionError,IndexError,KeyError,ValueError,struct.error,zlib.error) as exc:
        raise SaveSnapshotError('could not safely parse save snapshot') from exc
