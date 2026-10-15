extends Node2D
## A playable vertical slice. Dialogue, collision and battle values are demo-authored.

const Controls = preload("res://scripts/demo_input.gd")
const ArtTheme = preload("res://scripts/demo_theme.gd")
const DataContract = preload("res://scripts/data_contract.gd")
const BattleScene = preload("res://scenes/main.tscn")
const SCREEN := Vector2(816, 560)
const GRID := 16
const ZOOM := 2.0
var SPAWN := Vector2i.ZERO
var EXIT := Vector2i.ZERO
var NPCS: Array[Dictionary] = []
var WALK_REGIONS: Array[Rect2i] = []
var blocked_regions: Array[Rect2i] = []
var interior_regions: Array[Rect2i] = []
var exit_trigger := Rect2i()
var world_size := Vector2.ZERO
var map_definition: Dictionary = {}
var debug_boundaries := false
enum Mode { TITLE, EXPLORE, DIALOGUE, MENU, BATTLE, COMPLETE }

var mode: Mode = Mode.TITLE
var player_cell := SPAWN
var facing := Vector2i.DOWN
var draw_position := Vector2.ZERO
var move_from := Vector2.ZERO
var move_to := Vector2.ZERO
var move_remaining := 0.0
var walk_clock := 0.0
var quest_accepted := false
var battle_won := false
var battle_result_ready := false
var portrait_hd := true
var save_path := "user://chapter_demo_save.json"
var menu_index := 0
var dialogue_lines: Array[String] = []
var dialogue_index := 0
var dialogue_callback: Callable
var dialogue_return_mode: Mode = Mode.EXPLORE
var battle: Node2D
var pack: Dictionary = {}
var sprites: Dictionary = {}
var bg0: Texture2D
var roof: Texture2D
var portrait: Texture2D
var hd_portrait: Texture2D
var painted := false
var exterior: Texture2D
var npc_portraits: Dictionary = {}
var camera := Vector2.ZERO
var font: SystemFont
var ui_root: Control
var title_panel: PanelContainer
var menu_panel: PanelContainer
var menu_labels: Label
var dialogue_panel: PanelContainer
var dialogue_label: Label
var portrait_view: TextureRect
var hud: Label
var hint: Label
var title_label: Label
var title_buttons: Array[Button] = []
var notice := ""
var notice_seconds := 0.0


func _ready() -> void:
	Controls.setup()
	if not _load_map_definition():
		get_tree().quit(1)
		return
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	font = SystemFont.new()
	font.font_names = PackedStringArray(["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "sans-serif"])
	_load_assets()
	_build_ui()
	draw_position = _feet(player_cell)
	_update_camera()
	_refresh_ui()
	queue_redraw()


func _load_map_definition() -> bool:
	map_definition = DataContract.read("res://data/maps/castle-demo.json")
	if map_definition.is_empty() or int(map_definition.get("cell_size",0)) != GRID:
		push_error("Castle map requires art-spec v1 grid")
		return false
	world_size = Vector2(DataContract.cell(map_definition["world_size"]))
	SPAWN = DataContract.cell(map_definition["spawn"])
	player_cell = SPAWN
	var south_exit: Dictionary = map_definition["exits"][0]
	EXIT = DataContract.cell(south_exit["cell"])
	exit_trigger = DataContract.rectangle(south_exit["trigger_rect"])
	for value in map_definition["walk_regions"]:
		WALK_REGIONS.append(DataContract.rectangle(value))
	for value in map_definition["blocked_regions"]:
		blocked_regions.append(DataContract.rectangle(value))
	for value in map_definition["interior_regions"]:
		interior_regions.append(DataContract.rectangle(value))
	for value in map_definition["actors"]:
		var actor: Dictionary = value.duplicate(true)
		actor["cell"] = DataContract.cell(value["cell"])
		NPCS.append(actor)
	return true


func _inside_interior(cell: Vector2i) -> bool:
	for region in interior_regions:
		if region.has_point(cell):
			return true
	return false


func _load_assets() -> void:
	var path := "res://assets/demo/pack.json"
	if not FileAccess.file_exists(path):
		push_error("Demo asset pack missing: run tools/prepare_demo_assets.py first")
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary:
		push_error("Demo asset manifest is invalid")
		return
	pack = parsed
	painted = pack.get("art_edition", "") == "hd-painted-v1"
	if painted:
		texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR
	bg0 = load("res://assets/demo/castle_bg0.png") as Texture2D
	roof = load("res://assets/demo/castle_bg1.png") as Texture2D
	if painted:
		bg0 = load("res://assets/demo/hd/castle-interior.png") as Texture2D
		exterior = load("res://assets/demo/hd/castle-exterior.png") as Texture2D
		roof = null
		var gallery := load("res://assets/demo/hd/portraits.png") as Texture2D
		for i in 3:
			var face := AtlasTexture.new()
			face.atlas = gallery
			face.region = Rect2(float(i)*gallery.get_width()/3.0, 0, gallery.get_width()/3.0, gallery.get_height())
			npc_portraits[["mentor", "knight", "guard"][i]] = face
	for name in pack.get("sprites", {}):
		var frames: Array[Texture2D] = []
		var count: int = pack["sprites"][name]["form_count"]
		for i in count:
			var asset_path: String = pack["sprites"][name].get("asset_path", name)
			frames.append(load("res://assets/demo/%s/form_%04d.png" % [asset_path, i]) as Texture2D)
		sprites[name] = frames
	if sprites.has("portrait"):
		portrait = sprites["portrait"][0]
	if ResourceLoader.exists("res://assets/demo/portrait_hd.png"):
		hd_portrait = load("res://assets/demo/portrait_hd.png") as Texture2D
	else:
		portrait_hd = false


func _panel(position_value: Vector2, size_value: Vector2) -> PanelContainer:
	var panel := PanelContainer.new()
	panel.position = position_value
	panel.size = size_value
	var style := ArtTheme.panel()
	panel.add_theme_stylebox_override("panel", style)
	ui_root.add_child(panel)
	return panel


func _label(text: String, parent: Node, size_value := 18) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override("font_size", size_value)
	label.add_theme_color_override("font_color", Color("ede6d6"))
	parent.add_child(label)
	return label


func _build_ui() -> void:
	var layer := CanvasLayer.new()
	layer.layer = 10
	add_child(layer)
	ui_root = Control.new()
	ui_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	ui_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var theme := ArtTheme.create(font)
	ui_root.theme = theme
	layer.add_child(ui_root)
	var header := ColorRect.new()
	header.size = Vector2(816, 48)
	header.color = Color("172536")
	header.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui_root.add_child(header)
	hud = _label("", ui_root, 17)
	hud.position = Vector2(18, 10)
	var footer := ColorRect.new()
	footer.position = Vector2(0, 520)
	footer.size = Vector2(816, 40)
	footer.color = Color("172536")
	footer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui_root.add_child(footer)
	hint = _label("", ui_root, 15)
	hint.position = Vector2(16, 529)
	title_panel = _panel(Vector2(146, 120), Vector2(524, 325))
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 10)
	title_panel.add_child(box)
	title_label = _label("光明力量 · 第一章试玩", box, 30)
	title_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	var subtitle := _label("城堡探索 → 人物对话 → 回合战斗", box, 17)
	subtitle.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	var scope := _label("流程演示：对白、碰撞和战斗参数为试玩编排", box, 13)
	scope.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	scope.add_theme_color_override("font_color", Color("b6c2d0"))
	for i in 4:
		var button := Button.new()
		button.custom_minimum_size = Vector2(0, 34)
		button.focus_mode = Control.FOCUS_NONE
		button.pressed.connect(_title_action.bind(i))
		box.add_child(button)
		title_buttons.append(button)
	menu_panel = _panel(Vector2(200, 150), Vector2(416, 268))
	menu_labels = _label("", menu_panel, 20)
	dialogue_panel = _panel(Vector2(16, 368), Vector2(784, 145))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 20)
	dialogue_panel.add_child(row)
	portrait_view = TextureRect.new()
	portrait_view.custom_minimum_size = Vector2(130, 118)
	portrait_view.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	portrait_view.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	row.add_child(portrait_view)
	dialogue_label = _label("", row, 19)
	dialogue_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	dialogue_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var next_button := Button.new()
	next_button.text = "继续"
	next_button.focus_mode = Control.FOCUS_NONE
	next_button.pressed.connect(_advance_dialogue)
	row.add_child(next_button)


func _refresh_ui() -> void:
	if not is_instance_valid(ui_root):
		return
	ui_root.visible = mode != Mode.BATTLE
	title_panel.visible = mode == Mode.TITLE or mode == Mode.COMPLETE
	menu_panel.visible = mode == Mode.MENU
	dialogue_panel.visible = mode == Mode.DIALOGUE
	if mode == Mode.COMPLETE:
		title_label.text = "试玩完成 · 战斗胜利"
	else:
		title_label.text = "光明力量 · 高清试玩" if painted else "光明力量 · 第一章试玩"
	var names: Array[String] = ["开始新游戏", "继续存档", "操作说明", "退出游戏"]
	if mode == Mode.COMPLETE:
		names = ["回到城堡", "再次挑战战斗", "操作说明", "回到标题"]
	for i in title_buttons.size():
		title_buttons[i].text = ("▶ " if i == menu_index else "   ") + names[i]
		title_buttons[i].disabled = mode == Mode.TITLE and i == 1 and not FileAccess.file_exists(save_path)
	var objective := "找到城堡长者，接下出城任务"
	if quest_accepted:
		objective = "前往南侧道路出城，完成战斗"
	if battle_won:
		objective = "试玩已完成，可继续探索或再次挑战"
	hud.text = "第一章 · 城堡与庭院     目标：" + objective
	var interaction := _nearby_npc()
	if mode == Mode.EXPLORE:
		hint.text = "方向键 / WASD 移动   Enter / Z 对话   Tab 菜单"
		if not interaction.is_empty():
			hint.text = "Enter / Z：与%s交谈    Tab：菜单" % interaction["name"]
	elif mode == Mode.DIALOGUE:
		hint.text = "Enter / Z 继续    Esc / X 结束阅读"
	elif mode == Mode.MENU:
		hint.text = "上下选择   Enter / Z 确认   Esc / X 返回"
	else:
		hint.text = "上下选择   Enter / Z 确认"
	if notice_seconds > 0:
		hint.text = notice
	if mode == Mode.DIALOGUE and not dialogue_lines.is_empty():
		portrait_view.visible = not painted or portrait_hd
		dialogue_label.text = dialogue_lines[dialogue_index]
		portrait_view.texture = hd_portrait if portrait_hd and hd_portrait else portrait
		if painted and portrait_hd:
			var speaker := dialogue_lines[dialogue_index].get_slice("\n", 0)
			var person := "mentor" if speaker == "城堡长者" else ("knight" if speaker == "骑士伙伴" else ("guard" if speaker == "城门守卫" else ""))
			if npc_portraits.has(person):
				portrait_view.texture = npc_portraits[person]
		portrait_view.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR if portrait_hd and hd_portrait else CanvasItem.TEXTURE_FILTER_NEAREST
	if mode == Mode.MENU:
		var choices := _menu_choices()
		var lines: Array[String] = ["探索菜单", ""]
		for i in choices.size():
			lines.append(("▶ " if i == menu_index else "   ") + choices[i])
		menu_labels.text = "\n".join(lines)


func _menu_choices() -> Array[String]:
	var portrait_choice := ("显示" if portrait_hd else "隐藏") if painted else ("高清试作" if portrait_hd else "原作像素")
	return ["继续探索", "保存探索进度", "读取存档", "头像：" + portrait_choice, "回到标题"]


func _title_action(index: int) -> void:
	if mode == Mode.COMPLETE:
		match index:
			0:
				mode = Mode.EXPLORE
				menu_index = 0
			1:
				_start_battle()
			2:
				_show_help(Mode.COMPLETE)
			3:
				mode = Mode.TITLE
				menu_index = 0
	else:
		match index:
			0:
				_new_game()
			1:
				_load_save()
			2:
				_show_help(Mode.TITLE)
			3:
				get_tree().quit()
	_refresh_ui()
	queue_redraw()


func _new_game() -> void:
	quest_accepted = false
	battle_won = false
	player_cell = SPAWN
	facing = Vector2i.UP
	draw_position = _feet(player_cell)
	move_remaining = 0.0
	mode = Mode.EXPLORE
	_show_dialogue([
		"序章 · 城堡与庭院\n城堡里传来集结的消息。先去向长者了解情况。",
		"试玩目标\n向北进入城堡，与长者交谈；随后沿南侧道路出城。\n你可以随时按 Tab 保存进度。",
	])
	_update_camera()


func _show_help(return_mode: Mode) -> void:
	_show_dialogue([
		"操作说明\n方向键 / WASD：行走或移动战斗光标\nEnter / Z：对话、确认、选择",
		"操作说明\nEsc / X：返回或取消\nTab：探索菜单或战斗菜单\n战斗中 Space：待机",
		"存档说明\n存档保存探索进度与战斗前检查点。\n读取战斗检查点会从该战斗开局重新开始。",
	], Callable(), return_mode)


func _show_dialogue(lines: Array[String], callback := Callable(), return_mode: Mode = Mode.EXPLORE) -> void:
	dialogue_lines = lines
	dialogue_index = 0
	dialogue_callback = callback
	dialogue_return_mode = return_mode
	mode = Mode.DIALOGUE
	_refresh_ui()
	queue_redraw()


func _advance_dialogue() -> void:
	if mode != Mode.DIALOGUE:
		return
	dialogue_index += 1
	if dialogue_index < dialogue_lines.size():
		_refresh_ui()
		return
	var callback := dialogue_callback
	dialogue_callback = Callable()
	mode = dialogue_return_mode
	if callback.is_valid():
		callback.call()
	_refresh_ui()
	queue_redraw()


func _nearby_npc() -> Dictionary:
	for npc in NPCS:
		var cell: Vector2i = npc["cell"]
		if absi(cell.x - player_cell.x) + absi(cell.y - player_cell.y) <= 1:
			return npc
	return {}


func _interact() -> void:
	if move_remaining > 0:
		return
	var npc := _nearby_npc()
	if npc.is_empty():
		_notify("走近人物后按 Enter / Z 交谈。")
		return
	match npc["id"]:
		"mentor":
			if quest_accepted:
				_show_dialogue(["城堡长者\n伙伴们正在庭院等候。沿南侧道路出城，小心敌人的侦察兵。"])
			else:
				_show_dialogue(["城堡长者\n南侧道路出现了敌人的侦察兵。带上伙伴，去确认城外的情况。",
					"队长\n我明白了。我们会保护这条道路。"], _accept_quest)
		"knight":
			_show_dialogue(["骑士伙伴\n我已经准备好了。先听听长者的安排，出城后我们一起行动。",
				"战斗提示\n蓝色区域是可移动范围。移动后可以攻击，也可以按 Space 待机。"])
		"guard":
			_show_dialogue(["城门守卫\n南侧道路就在桥外。任务接好后走到道路尽头，即可开始战斗。"])


func _accept_quest() -> void:
	quest_accepted = true
	_notify("任务已接受：沿南侧道路出城。")
	_save_game("castle", false)


func _is_walkable(cell: Vector2i) -> bool:
	if cell.x < 0 or cell.y < 0 or cell.x * GRID >= world_size.x or cell.y * GRID >= world_size.y:
		return false
	for region in blocked_regions:
		if region.has_point(cell):
			return false
	var allowed := false
	for region in WALK_REGIONS:
		if region.has_point(cell):
			allowed = true
			break
	if not allowed:
		return false
	for npc in NPCS:
		if npc["cell"] == cell:
			return false
	return true


func _try_step(direction_value: Vector2i) -> bool:
	if mode != Mode.EXPLORE or move_remaining > 0 or direction_value == Vector2i.ZERO:
		return false
	facing = direction_value
	var destination := player_cell + direction_value
	if not _is_walkable(destination):
		queue_redraw()
		return false
	move_from = draw_position
	move_to = _feet(destination)
	player_cell = destination
	move_remaining = 0.16
	return true


func _arrival() -> void:
	if exit_trigger.has_point(player_cell):
		if quest_accepted:
			_show_dialogue(["南侧道路\n敌人的侦察兵正在逼近。伙伴已经集结，准备迎战！"], _start_battle)
		else:
			_show_dialogue(["队长\n先去城堡向长者了解任务，再带伙伴出城。"])
			player_cell = Vector2i(player_cell.x, EXIT.y - 1)
			draw_position = _feet(player_cell)
	_refresh_ui()


func _feet(cell: Vector2i) -> Vector2:
	return Vector2(cell * GRID) + Vector2(GRID / 2.0, GRID / 2.0)


func _update_camera() -> void:
	camera = draw_position - Vector2(408, 260) / ZOOM
	camera.x = clampf(camera.x, 0, maxf(0, world_size.x - SCREEN.x / ZOOM))
	camera.y = clampf(camera.y, 0, maxf(0, world_size.y - 472.0 / ZOOM))


func _physics_process(delta: float) -> void:
	if mode != Mode.EXPLORE:
		return
	if move_remaining > 0:
		move_remaining = maxf(0.0, move_remaining - delta)
		draw_position = move_from.lerp(move_to, 1.0 - move_remaining / 0.16)
		walk_clock += delta
		_update_camera()
		queue_redraw()
		if move_remaining == 0:
			_arrival()
	else:
		var direction_value: Vector2i = Controls.held_direction()
		if direction_value != Vector2i.ZERO:
			_try_step(direction_value)
		else:
			walk_clock = 0.0


func _process(delta: float) -> void:
	if notice_seconds > 0:
		notice_seconds = maxf(0.0, notice_seconds - delta)
		if notice_seconds == 0:
			_refresh_ui()


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("demo_debug") and mode != Mode.BATTLE:
		debug_boundaries = not debug_boundaries
		get_viewport().set_input_as_handled()
		queue_redraw()
		return
	if mode == Mode.BATTLE:
		return
	var direction_value: Vector2i = Controls.direction(event)
	if mode == Mode.EXPLORE:
		if event.is_action_pressed("demo_confirm"):
			_interact()
		elif event.is_action_pressed("demo_menu") or event.is_action_pressed("demo_cancel"):
			menu_index = 0
			mode = Mode.MENU
			_refresh_ui()
		else:
			return
	elif mode == Mode.DIALOGUE:
		if event.is_action_pressed("demo_confirm"):
			_advance_dialogue()
		elif event.is_action_pressed("demo_cancel"):
			# Closing a message executes its completion callback so accepting a
			# quest or starting a battle cannot be silently lost.
			dialogue_index = dialogue_lines.size() - 1
			_advance_dialogue()
		else:
			return
	elif mode == Mode.MENU or mode == Mode.TITLE or mode == Mode.COMPLETE:
		var count := _menu_choices().size() if mode == Mode.MENU else 4
		if direction_value == Vector2i.UP or direction_value == Vector2i.DOWN:
			menu_index = posmod(menu_index + direction_value.y, count)
			_refresh_ui()
		elif event.is_action_pressed("demo_confirm"):
			if mode == Mode.MENU:
				_menu_action()
			else:
				_title_action(menu_index)
		elif mode == Mode.MENU and (event.is_action_pressed("demo_cancel") or event.is_action_pressed("demo_menu")):
			mode = Mode.EXPLORE
			_refresh_ui()
		else:
			return
	get_viewport().set_input_as_handled()
	queue_redraw()


func _menu_action() -> void:
	match menu_index:
		0:
			mode = Mode.EXPLORE
		1:
			_save_game("castle")
		2:
			_load_save()
		3:
			portrait_hd = not portrait_hd
			_notify("头像显示已切换。")
		4:
			mode = Mode.TITLE
			menu_index = 0
	_refresh_ui()


func _notify(text: String) -> void:
	notice = text
	notice_seconds = 2.5
	_refresh_ui()


func _save_game(phase := "castle", show_notice := true) -> bool:
	var file := FileAccess.open(save_path, FileAccess.WRITE)
	if file == null:
		_notify("保存失败，请检查存档目录。")
		return false
	var data := {"version": 1, "phase": phase, "cell": [player_cell.x, player_cell.y],
		"facing": [facing.x, facing.y], "quest_accepted": quest_accepted,
		"battle_won": battle_won, "portrait_hd": portrait_hd}
	file.store_string(JSON.stringify(data))
	file.close()
	if show_notice:
		_notify("进度已保存。")
	return true


func _load_save() -> bool:
	if not FileAccess.file_exists(save_path):
		_notify("还没有存档，请先开始新游戏。")
		return false
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(save_path))
	if not parsed is Dictionary or parsed.get("version", 0) != 1:
		_notify("存档无法读取。")
		return false
	var data: Dictionary = parsed
	var cell_data: Variant = data.get("cell", [])
	var face_data: Variant = data.get("facing", [])
	if not cell_data is Array or cell_data.size() != 2 or not face_data is Array or face_data.size() != 2:
		_notify("存档位置无效。")
		return false
	for coordinate in cell_data + face_data:
		if not (coordinate is float or coordinate is int) or not is_finite(float(coordinate)):
			_notify("存档位置无效。")
			return false
	var cell := Vector2i(int(cell_data[0]), int(cell_data[1]))
	var direction_value := Vector2i(int(face_data[0]), int(face_data[1]))
	if not _is_walkable(cell) or direction_value not in [Vector2i.UP, Vector2i.DOWN, Vector2i.LEFT, Vector2i.RIGHT]:
		_notify("存档位置不在试玩区域内。")
		return false
	var phase: String = str(data.get("phase", "castle"))
	if phase not in ["castle", "battle", "complete"]:
		_notify("存档阶段无效。")
		return false
	player_cell = cell
	facing = direction_value
	draw_position = _feet(player_cell)
	move_remaining = 0.0
	quest_accepted = bool(data.get("quest_accepted", false))
	battle_won = bool(data.get("battle_won", false))
	portrait_hd = bool(data.get("portrait_hd", false)) and hd_portrait != null
	mode = Mode.COMPLETE if phase == "complete" else Mode.EXPLORE
	_update_camera()
	if phase == "battle":
		_start_battle()
	_notify("存档已读取。")
	_refresh_ui()
	queue_redraw()
	return true


func _start_battle() -> void:
	if is_instance_valid(battle):
		battle.queue_free()
	mode = Mode.BATTLE
	battle_result_ready = false
	_save_game("battle", false)
	battle = BattleScene.instantiate() as Node2D
	battle.campaign_mode = true
	battle.battle_finished.connect(_on_battle_finished)
	battle.leave_requested.connect(_leave_battle, CONNECT_DEFERRED)
	add_child(battle)
	_refresh_ui()
	queue_redraw()


func _on_battle_finished(win: bool) -> void:
	battle_result_ready = true
	if win:
		battle_won = true
		_save_game("complete", false)


func _leave_battle() -> void:
	if not is_instance_valid(battle) or battle.busy:
		return
	var completed: bool = battle.state == battle.State.GAME_OVER and battle.last_result
	remove_child(battle)
	battle.queue_free()
	battle = null
	mode = Mode.COMPLETE if completed else Mode.EXPLORE
	player_cell = SPAWN
	draw_position = _feet(player_cell)
	move_remaining = 0.0
	menu_index = 0
	_update_camera()
	_refresh_ui()
	queue_redraw()


func _frame_index() -> int:
	var base := 0
	if facing == Vector2i.UP:
		base = 3
	elif facing == Vector2i.LEFT:
		base = 6
	elif facing == Vector2i.RIGHT:
		base = 9
	var frame_seconds: float = pack.get("sprite_spec",{}).get("frame_seconds",0.12)
	return base + (int(walk_clock / frame_seconds) % 3 if move_remaining > 0 else 0)


func _draw_sprite(name: String, feet: Vector2, index: int) -> void:
	var frames: Array = sprites.get(name, [])
	if frames.is_empty():
		return
	var canvas: Dictionary = pack["sprites"][name]["canvas"]
	var anchor_data: Array = canvas["anchor"]
	var anchor := Vector2(float(anchor_data[0]), float(anchor_data[1]))
	var scale_value: float = pack["sprites"][name].get("world_scale", 1.0)
	var texture: Texture2D = frames[index % frames.size()]
	draw_ellipse_shadow(feet)
	draw_texture_rect(texture, Rect2(feet-anchor*scale_value, Vector2(texture.get_size())*scale_value), false)

func draw_ellipse_shadow(feet: Vector2) -> void:
	if painted:
		draw_set_transform(Vector2(0, 48) - camera * ZOOM, 0, Vector2(ZOOM, ZOOM))
		draw_colored_polygon(PackedVector2Array([feet+Vector2(-8,-1),feet+Vector2(-5,-3),feet+Vector2(5,-3),feet+Vector2(8,-1),feet+Vector2(5,1),feet+Vector2(-5,1)]), Color(0.05,0.1,0.08,0.22))


func _draw() -> void:
	if mode == Mode.BATTLE:
		return
	draw_rect(Rect2(Vector2.ZERO, SCREEN), Color("0c1724"))
	if bg0:
		draw_set_transform(Vector2(0, 48) - camera * ZOOM, 0, Vector2(ZOOM, ZOOM))
		var inside := _inside_interior(player_cell)
		var background: Texture2D = exterior if painted and not inside else bg0
		draw_texture_rect(background, Rect2(Vector2.ZERO, world_size), false)
		var actors: Array[Dictionary] = []
		for npc in NPCS:
			if painted and npc.get("interior_only",false) and not inside:
				continue
			actors.append({"sprite": npc["sprite"], "feet": _feet(npc["cell"]), "frame": 0, "npc": npc})
		actors.append({"sprite": "hero", "feet": draw_position, "frame": _frame_index()})
		actors.sort_custom(func(a, b): return a["feet"].y < b["feet"].y)
		for actor in actors:
			_draw_sprite(actor["sprite"], actor["feet"], actor["frame"])
			if actor.has("npc") and actor["npc"]["id"] == "mentor" and not quest_accepted:
				draw_string(font, actor["feet"] + Vector2(-3, -36), "!", HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Color("ffe07b"))
		if roof and not inside:
			draw_texture(roof, Vector2.ZERO)
		if debug_boundaries:
			_draw_boundary_overlay()
		draw_set_transform(Vector2.ZERO)
	if mode == Mode.TITLE or mode == Mode.COMPLETE:
		draw_rect(Rect2(Vector2.ZERO, SCREEN), Color(0.02, 0.06, 0.1, 0.6))
	if debug_boundaries:
		draw_rect(Rect2(0,48,816,25),Color(0.02,0.08,0.1,0.9))
		draw_string(font,Vector2(12,65),"F3  GREEN: walk  RED: blocked  BLUE: interior  GOLD: event",HORIZONTAL_ALIGNMENT_LEFT,-1,13,Color.WHITE)

func _draw_boundary_overlay() -> void:
	for y in int(world_size.y / GRID):
		for x in int(world_size.x / GRID):
			var cell := Vector2i(x,y)
			var rectangle := Rect2(Vector2(cell*GRID),Vector2(GRID,GRID))
			draw_rect(rectangle,Color(0.1,0.9,0.4,0.14) if _is_walkable(cell) else Color(1,0.12,0.1,0.14))
			draw_rect(rectangle,Color(0,0,0,0.15),false,0.35)
	for region in interior_regions:
		draw_rect(Rect2(Vector2(region.position*GRID),Vector2(region.size*GRID)),Color("58b8ff"),false,1)
	draw_rect(Rect2(Vector2(exit_trigger.position*GRID),Vector2(exit_trigger.size*GRID)),Color("ffce66"),false,2)
	for marker in map_definition.get("landmarks",[]):
		var rectangle := DataContract.rectangle(marker["world_rect"])
		draw_rect(Rect2(rectangle),Color("ff97ed"),false,1)
	for actor in NPCS:
		draw_string(font,_feet(actor["cell"])+Vector2(-12,-36),actor["id"],HORIZONTAL_ALIGNMENT_LEFT,-1,8,Color.WHITE)
