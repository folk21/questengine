from questengine.domain.model import Entity, Exit, Item, Location, World

CITADEL = World(
    id="forgotten_citadel", version=1, title="The Forgotten Citadel",
    start="cellar", goal="courtyard",
    locations=(
        Location("cellar", "the cellar", "A dying torch lights an old chest, an iron gate and a narrow passage.", (Exit("library"), Exit("hall", frozenset({"gate_open"})))),
        Location("library", "the library", "Dusty shelves surround a stone pedestal.", (Exit("cellar"),)),
        Location("hall", "the guard hall", "Beyond the gate, moonlight shines through a sealed outer door.", (Exit("cellar"), Exit("courtyard", frozenset({"outer_open"})))),
        Location("courtyard", "the courtyard", "Cold night air fills your lungs. You are free."),
    ),
    items=(
        Item("torch", "torch", "A smoky torch."),
        Item("lockpick", "lockpick", "A slender steel pick."),
        Item("rusty_key", "rusty key", "An iron key hidden in the chest.", "cellar", frozenset({"chest_searched"})),
        Item("potion", "healing potion", "Restores up to 25 HP.", "library", healing=25),
        Item("seal", "silver seal", "The seal of the citadel's keepers.", "library", frozenset({"pedestal_searched"})),
    ),
    entities=(
        Entity("chest", "chest", "cellar", "You lift the rotten lining of the chest. A rusty key lies beneath it.", reveals="chest_searched"),
        Entity("gate", "iron gate", "cellar", "A heavy gate. A key or a lockpick might open it.", unlock_item="rusty_key", unlock_flag="gate_open", difficulty=12, failure_damage=8),
        Entity("pedestal", "pedestal", "library", "A silver seal rests beneath a thin layer of dust.", reveals="pedestal_searched"),
        Entity("outer_door", "outer door", "hall", "A silver emblem is missing from the door.", unlock_item="seal", unlock_flag="outer_open"),
    ),
    initial_inventory=frozenset({"torch", "lockpick"}),
)
