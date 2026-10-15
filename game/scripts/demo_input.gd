extends RefCounted

const KEYS := {
	"demo_up": [KEY_UP, KEY_W], "demo_down": [KEY_DOWN, KEY_S],
	"demo_left": [KEY_LEFT, KEY_A], "demo_right": [KEY_RIGHT, KEY_D],
	"demo_confirm": [KEY_ENTER, KEY_KP_ENTER, KEY_Z],
	"demo_cancel": [KEY_ESCAPE, KEY_X], "demo_menu": [KEY_TAB],
	"demo_wait": [KEY_SPACE],
	"demo_debug": [KEY_F3],
}

static func setup() -> void:
	for action in KEYS:
		if InputMap.has_action(action):
			continue
		InputMap.add_action(action)
		for code in KEYS[action]:
			var event := InputEventKey.new()
			event.physical_keycode = code
			InputMap.action_add_event(action, event)

static func direction(event: InputEvent) -> Vector2i:
	if event.is_action_pressed("demo_up", true):
		return Vector2i.UP
	if event.is_action_pressed("demo_down", true):
		return Vector2i.DOWN
	if event.is_action_pressed("demo_left", true):
		return Vector2i.LEFT
	if event.is_action_pressed("demo_right", true):
		return Vector2i.RIGHT
	return Vector2i.ZERO

static func held_direction() -> Vector2i:
	for pair in [["demo_up", Vector2i.UP], ["demo_down", Vector2i.DOWN],
		["demo_left", Vector2i.LEFT], ["demo_right", Vector2i.RIGHT]]:
		if Input.is_action_pressed(pair[0]):
			return pair[1]
	return Vector2i.ZERO
