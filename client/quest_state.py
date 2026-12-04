"""Read active quest objectives from a decoded save, without assigning AP checks.

Objectives can disappear when the quest advances. Personal quest arrays belong
to different players; their indices here are diagnostic, not player IDs.
"""
import struct


def _properties(data, reader, start, end):
    position = start
    while position < end:
        name, after_name = reader.rstr(data, position)
        if name == 'None':
            if after_name != end:
                raise ValueError('unexpected trailing quest data')
            return
        kind, size_offset, payload, extra = reader.prop_head(data, after_name)
        size = struct.unpack_from('<q', data, size_offset)[0]
        next_position = payload + size
        if size < 0 or next_position > end:
            raise ValueError('quest property outside enclosing struct')
        yield name, kind, extra, position, payload, size
        position = next_position
    raise ValueError('unterminated quest struct')


def _objectives(data, reader, array_offset):
    _, entries = reader.struct_array(data, array_offset)
    result = {}
    for start, end in entries:
        fields = {}
        for name, kind, _, _, payload, size in _properties(data, reader, start, end):
            if name in ('ObjectiveId', 'Progress'):
                if name in fields:
                    raise ValueError('duplicate objective field')
                if name == 'ObjectiveId' and kind == 'StrProperty':
                    value, after = reader.rstr(data, payload)
                    if after != payload + size: raise ValueError('invalid objective id')
                elif name == 'Progress' and kind == 'IntProperty' and size == 4:
                    value = struct.unpack_from('<i', data, payload)[0]
                else:
                    raise ValueError('unexpected objective field type')
                fields[name] = value
        identity, progress = fields.get('ObjectiveId'), fields.get('Progress')
        if not identity or not isinstance(progress, int) or progress < 0 or identity in result:
            raise ValueError('invalid or duplicate objective')
        result[identity] = progress
    return result


def active_quests(data, reader):
    """Return arrays of quest records grouped by shared/personal save scope.

    Numeric progress is raw game data, not proof of completion: each objective's
    target and lifetime must be established before it can be sent to AP.
    """
    result = {}
    for scope, property_name in (('shared', 'ActiveSharedQuests'), ('personal', 'ActivePersonalQuests')):
        groups = []
        for offset in reader.find_arrays(data, property_name):
            _, entries = reader.struct_array(data, offset)
            quests = {}
            for start, end in entries:
                quest_name = None
                objectives = None
                for name, kind, extra, prop_offset, payload, size in _properties(data, reader, start, end):
                    if name == 'QuestName':
                        if quest_name is not None or kind != 'NameProperty': raise ValueError('invalid quest name')
                        quest_name, after = reader.rstr(data, payload)
                        if after != payload + size: raise ValueError('invalid quest name bounds')
                    elif name == 'ActiveObjectives':
                        if objectives is not None or kind != 'ArrayProperty' or extra != 'StructProperty':
                            raise ValueError('invalid objective array')
                        objectives = _objectives(data, reader, prop_offset)
                if not quest_name or objectives is None or quest_name in quests:
                    raise ValueError('invalid or duplicate quest')
                quests[quest_name] = objectives
            groups.append(quests)
        result[scope] = groups
    return result
