"""Validate and build the experimental world-bound recipe gate configuration."""
from prepare_construct_gate import make_config

def make_recipe_config(*,world,recipes,known,saved,sink='CopperWire',existing_markers=()):
    if not isinstance(world,str) or not world or any(c in world for c in '\t\r\n'):
        raise ValueError('Invalid saved world ID')
    if list(existing_markers):
        raise ValueError('Existing recipe grant markers must be inspected before preparing a new gate')
    return 'world\t'+world+'\n'+make_config(sink=sink,unlocks=recipes,known=known,saved_unlocks=saved)
