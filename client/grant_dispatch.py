"""Experimental save-verified grant dispatcher; not connected to a live game.

The game request adapter must implement idempotent unlocks and check WorldId at
execution time. A snapshot proves only on-disk state, not that the game is still
running the same world. Never wire this to real saves without a live handshake.
"""

class GrantError(RuntimeError): pass
class WorldMismatch(GrantError): pass
class UnexpectedUnlock(GrantError): pass
class UnknownItem(GrantError): pass

def process_one(journal, *, runtime_world_id, saved_world_id, saved_unlocks, registry, request, awaiting_save=frozenset(), noop_items=frozenset(), saved_key=lambda index, unlock: unlock):
    """Return idle/requested/awaiting_save/confirmed; confirm only after save.

    `registry` maps AP item IDs to exact game unlock IDs. `request(index, name)`
    is a caller-provided, idempotent transport; it can be invoked again after a
    crash. The caller is responsible for passing fresh, trustworthy observations.
    """
    expected=journal.binding()[2]
    if not expected or runtime_world_id!=expected or saved_world_id!=expected:
        raise WorldMismatch('live or saved world does not match journal binding')
    pending=journal.pending()
    if not pending: return 'idle'
    # Saved unlock IDs are Unreal FNames, which compare case-insensitively.
    saved_keys={value.casefold() for value in saved_unlocks if isinstance(value,str)}
    # Do not hold up later items while an already-invoked grant waits for the
    # next save. Confirm a waiting item as soon as its saved unlock appears.
    selected=None
    for candidate in pending:
        candidate_index,candidate_item,_,_=candidate
        candidate_unlock=registry.get(candidate_item)
        if isinstance(candidate_unlock,str):candidate_unlock=saved_key(candidate_index,candidate_unlock)
        if candidate_index not in awaiting_save or (isinstance(candidate_unlock,str) and candidate_unlock.casefold() in saved_keys and journal.has_receipt(candidate_index)):
            selected=candidate;break
    if selected is None:return 'awaiting_save'
    index,item,_,_=selected
    if item in noop_items:
        journal.acknowledge(index)
        return 'confirmed_noop'
    if item not in registry: raise UnknownItem(f'unsupported item ID {item}')
    unlock=registry[item]
    if not isinstance(unlock,str) or not unlock: raise UnknownItem(f'invalid unlock for item {item}')
    if saved_key(index,unlock).casefold() in saved_keys:
        if not journal.has_intent(index):
            # The same blueprint may have been delivered earlier, for example
            # by a room cheat before its original location was checked.
            # Resource bundles have per-index saved keys, so cannot enter this
            # branch based on another delivery's receipt.
            if not unlock.startswith('resource:'):
                # Existing blueprints/chips/modules/recipes are already satisfied
                # by the save; acknowledge instead of disconnecting the session.
                journal.acknowledge(index)
                return 'confirmed'
            raise UnexpectedUnlock('unlock exists before this AP grant was requested')
        if journal.has_receipt(index):
            journal.acknowledge(index)
            return 'confirmed'
    journal.record_intent(index)
    request(index,unlock)
    return 'requested'
