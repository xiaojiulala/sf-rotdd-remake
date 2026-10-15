extends SceneTree
## Exercises real keyboard events and the exploration-to-battle state machine.

var failures: Array[String] = []
var chapter: Node2D

func _initialize() -> void:
	_run.call_deferred()

func _check(condition: bool, message: String) -> void:
	if condition:
		print("PASS: " + message)
	else:
		failures.append(message)
		push_error("FAIL: " + message)

func _key(code: Key) -> void:
	var press := InputEventKey.new()
	press.physical_keycode = code
	press.keycode = code
	press.pressed = true
	Input.parse_input_event(press)
	await process_frame
	await physics_frame
	var release := InputEventKey.new()
	release.physical_keycode = code
	release.keycode = code
	Input.parse_input_event(release)
	await process_frame

func _run() -> void:
	chapter = load("res://scenes/chapter.tscn").instantiate() as Node2D
	var directory := ProjectSettings.globalize_path("res://../out")
	DirAccess.make_dir_recursive_absolute(directory)
	chapter.save_path = directory.path_join("demo-integration-save.json")
	if FileAccess.file_exists(chapter.save_path):
		DirAccess.remove_absolute(chapter.save_path)
	root.add_child(chapter)
	await process_frame
	_check(chapter.bg0 != null and chapter.sprites.has("hero"), "castle and sprite assets loaded")
	if chapter.painted:
		_check(chapter.exterior != null and chapter.npc_portraits.size() == 3, "painted exterior and three NPC portraits loaded")
		for name in ["hero","knight","archer","mentor","guard","enemy","dwarf","dark_knight"]:
			var frames: Array = chapter.sprites.get(name, [])
			_check(frames.size() == 12 and frames.all(func(texture): return texture != null and texture.get_size() == Vector2(256,256)), "HD 12-frame atlas loaded: "+name)
		var definition: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/maps/south-road-demo.json"))
		_check(chapter.pack.get("terrain_layout", []) == definition["layout"], "painted battle terrain matches movement rules")
	_check(chapter.mode == chapter.Mode.TITLE, "title screen is initial state")
	await _key(KEY_DOWN)
	_check(chapter.menu_index == 1, "keyboard navigates title choices")
	await _key(KEY_UP)
	await _key(KEY_ENTER)
	_check(chapter.mode == chapter.Mode.DIALOGUE, "keyboard starts new game and intro dialogue")
	await _key(KEY_Z)
	await _key(KEY_Z)
	_check(chapter.mode == chapter.Mode.EXPLORE, "confirm advances dialogue into exploration")
	await _key(KEY_F3)
	_check(chapter.debug_boundaries,"F3 enables boundary overlay")
	await _key(KEY_F3)
	_check(not chapter.debug_boundaries,"F3 disables boundary overlay")
	_check(not chapter._is_walkable(Vector2i(-1,0)) and not chapter._is_walkable(Vector2i(60,44)),"world boundaries block out-of-range movement")
	_check(chapter._is_walkable(Vector2i(30,30)) and not chapter._is_walkable(Vector2i(32,30)) and not chapter._is_walkable(Vector2i(31,20)),"door openings stay passable while adjacent east walls block movement")
	await _key(KEY_A)
	await create_timer(0.22).timeout
	_check(chapter.player_cell == Vector2i(29, 25), "WASD held input moves one exploration step")
	chapter.player_cell = Vector2i(30, 13)
	chapter.draw_position = chapter._feet(chapter.player_cell)
	chapter.move_remaining = 0.0
	_check(not chapter._try_step(Vector2i.UP), "NPC occupies a blocked collision cell")
	await _key(KEY_ENTER)
	_check(chapter.mode == chapter.Mode.DIALOGUE, "confirm interacts with nearby quest NPC")
	await _key(KEY_Z)
	await _key(KEY_Z)
	_check(chapter.quest_accepted, "quest callback completes")
	await _key(KEY_TAB)
	await _key(KEY_DOWN)
	await _key(KEY_ENTER)
	_check(FileAccess.file_exists(chapter.save_path), "exploration menu writes a save")
	await _key(KEY_ESCAPE)
	chapter.player_cell = Vector2i(31, 25)
	chapter.draw_position = chapter._feet(chapter.player_cell)
	await _key(KEY_TAB)
	await _key(KEY_DOWN)
	await _key(KEY_DOWN)
	await _key(KEY_ENTER)
	_check(chapter.mode == chapter.Mode.EXPLORE and chapter.player_cell == Vector2i(30, 13), "load restores position and returns from menu")
	var valid_save := FileAccess.get_file_as_string(chapter.save_path)
	var invalid := FileAccess.open(chapter.save_path, FileAccess.WRITE)
	invalid.store_string('{"version":1,"cell":[null,0],"facing":[0,1]}')
	invalid.close()
	_check(not chapter._load_save(), "malformed save rejected without corrupting state")
	var restore := FileAccess.open(chapter.save_path, FileAccess.WRITE)
	restore.store_string(valid_save)
	restore.close()
	chapter.player_cell = chapter.EXIT
	chapter.draw_position = chapter._feet(chapter.player_cell)
	chapter._arrival()
	_check(chapter.mode == chapter.Mode.DIALOGUE, "south exit opens battle transition")
	await _key(KEY_ENTER)
	await process_frame
	_check(chapter.mode == chapter.Mode.BATTLE and chapter.battle != null, "dialogue starts battle scene")
	if chapter.battle == null:
		quit(1)
		return
	var checkpoint := FileAccess.get_file_as_string(chapter.save_path)
	var battle: Node2D = chapter.battle
	_check(battle.units.size() == 7 and battle.units[0].tex != null, "battle loads party, enemies and sprites")
	if chapter.painted:
		_check(battle.units.all(func(unit): return unit.frames.size() == 12 and unit.frames.all(func(texture): return texture != null)), "battle loads all directional animation frames")
		_check(battle.units[5].tex != battle.units[6].tex, "dwarf and dark knight use distinct HD designs")
	await _key(KEY_Z)
	_check(battle.state == battle.State.UNIT_SELECTED, "keyboard selects an ally")
	await _key(KEY_RIGHT)
	await _key(KEY_ENTER)
	await create_timer(0.15).timeout
	_check(battle.state == battle.State.CHOOSE_ACTION and battle.selected.cell == Vector2i(3, 8), "keyboard moves selected unit")
	await _key(KEY_X)
	_check(battle.selected.cell == Vector2i(2, 8) and battle.state == battle.State.UNIT_SELECTED, "cancel undoes uncommitted movement")
	await _key(KEY_ENTER)
	await create_timer(0.15).timeout
	await _key(KEY_SPACE)
	_check(battle.state == battle.State.PLAYER_IDLE and battle.units[0].done, "Space commits unit action as wait")
	await _key(KEY_TAB)
	_check(battle.battle_menu_open, "Tab opens battle menu")
	await _key(KEY_ESCAPE)
	_check(not battle.battle_menu_open, "cancel closes battle menu")
	await _key(KEY_TAB)
	await _key(KEY_ENTER)
	await create_timer(4.0).timeout
	_check(battle.turn == 2 and battle.state == battle.State.PLAYER_IDLE and not battle.busy, "enemy AI returns control to the next player turn")
	var attacker: Variant = battle.units[0]
	attacker.atk = 200
	var targets: Array = battle.units.filter(func(unit): return unit.team == 1)
	for target in targets:
		target.hp = 1
		await battle._attack(attacker, target)
	_check(battle.state == battle.State.GAME_OVER and chapter.battle_won, "damage, defeat and victory propagate to chapter state")
	await _key(KEY_ENTER)
	_check(chapter.mode == chapter.Mode.COMPLETE and chapter.battle == null, "confirm exits victorious battle into completion screen")
	var completed: Variant = JSON.parse_string(FileAccess.get_file_as_string(chapter.save_path))
	_check(completed.get("phase") == "complete", "victory persists completion progress")
	var checkpoint_file := FileAccess.open(chapter.save_path, FileAccess.WRITE)
	checkpoint_file.store_string(checkpoint)
	checkpoint_file.close()
	_check(chapter._load_save(), "battle checkpoint save loads")
	await process_frame
	_check(chapter.mode == chapter.Mode.BATTLE and chapter.battle.units.size() == 7, "battle checkpoint restarts with original party and enemy counts")
	chapter._leave_battle()
	await process_frame
	chapter.queue_free()
	await process_frame
	DirAccess.remove_absolute(directory.path_join("demo-integration-save.json"))
	print("CHAPTER_INTEGRATION: " + ("PASSED" if failures.is_empty() else "FAILED") + " (" + str(failures.size()) + " failures)")
	quit(0 if failures.is_empty() else 1)
