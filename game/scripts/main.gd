extends Node2D
## Minimal Shining Force-like tactics prototype.
## Graphics are placeholders; drop PNGs into res://assets/tiles and res://assets/units to replace them.

signal battle_finished(win: bool)
signal leave_requested
const Controls = preload("res://scripts/demo_input.gd")
const ArtTheme = preload("res://scripts/demo_theme.gd")
const DataContract = preload("res://scripts/data_contract.gd")
var DEMO_SPRITES: Dictionary = {}
var map_definition: Dictionary = {}
var art_spec: Dictionary = {}

const COLS := 12
const ROWS := 10
const TILE := 48
const MAP_W := COLS * TILE
const MAP_H := ROWS * TILE
const PANEL_W := 240
const DIRS := [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]

enum Terrain { GRASS, FOREST, HILL, WATER, MOUNTAIN }
enum State { PLAYER_IDLE, UNIT_SELECTED, CHOOSE_ACTION, ENEMY_TURN, GAME_OVER }

const TERRAIN_CHARS := {".": Terrain.GRASS, "f": Terrain.FOREST, "h": Terrain.HILL, "w": Terrain.WATER, "m": Terrain.MOUNTAIN}
var TERRAIN_COST := {Terrain.GRASS: 1, Terrain.FOREST: 2, Terrain.HILL: 2, Terrain.WATER: 99, Terrain.MOUNTAIN: 99}
var TERRAIN_DEF := {Terrain.GRASS: 0, Terrain.FOREST: 1, Terrain.HILL: 2, Terrain.WATER: 0, Terrain.MOUNTAIN: 0}
const TERRAIN_NAME := {Terrain.GRASS: "草地", Terrain.FOREST: "森林", Terrain.HILL: "丘陵", Terrain.WATER: "水域", Terrain.MOUNTAIN: "山地"}
const TERRAIN_COLOR := {
	Terrain.GRASS: Color("5fa04e"), Terrain.FOREST: Color("2f6b34"), Terrain.HILL: Color("9c8a52"),
	Terrain.WATER: Color("3a6fb5"), Terrain.MOUNTAIN: Color("6d6460"),
}
const TERRAIN_TEX := {
	Terrain.GRASS: "res://assets/tiles/grass.png", Terrain.FOREST: "res://assets/tiles/forest.png",
	Terrain.HILL: "res://assets/tiles/hill.png", Terrain.WATER: "res://assets/tiles/water.png",
	Terrain.MOUNTAIN: "res://assets/tiles/mountain.png",
}

var MAP_LAYOUT: Array[String] = []
var UNIT_DEFS: Array = []
const LEADER := "麦克斯"


class Unit:
	var name: String
	var job: String
	var sprite_key: String
	var team: int
	var max_hp: int
	var hp: int
	var atk: int
	var def: int
	var mov: int
	var rmin: int
	var rmax: int
	var cell: Vector2i
	var draw_pos: Vector2
	var done := false
	var tex: Texture2D
	var frames: Array[Texture2D] = []
	var facing := Vector2i.DOWN
	var walking := false


var terrain: Array = []  # terrain[y][x]
var tile_tex := {}
var units: Array[Unit] = []
var state: State = State.PLAYER_IDLE
var selected: Unit = null
var origin_cell := Vector2i.ZERO
var move_range := {}  # Vector2i -> cost
var reach_prev := {}  # Vector2i -> Vector2i
var attack_cells: Array[Vector2i] = []
var hover := Vector2i(-1, -1)
var turn := 1
var busy := false
var popups: Array = []  # [{pos, text, color, life}]
var log_lines: Array[String] = []

var font: SystemFont
var ui_turn: Label
var ui_info: Label
var ui_terrain: Label
var ui_log: Label
var ui_banner: Label
var btn_wait: Button
var btn_cancel: Button
var btn_end: Button
var btn_restart: Button
var campaign_mode := false
var last_result := false
var battle_menu_open := false
var battle_menu_index := 0
var battle_menu: PanelContainer
var battle_menu_buttons: Array[Button] = []
var painted := false
var battlefield: Texture2D


func _ready() -> void:
	Controls.setup()
	if not _load_map_definition():
		get_tree().quit(1)
		return
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	painted = ResourceLoader.exists("res://assets/demo/hd/battle-ground.png")
	if painted:
		texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR
		battlefield = load("res://assets/demo/hd/battle-ground.png") as Texture2D
	font = SystemFont.new()
	font.font_names = PackedStringArray(["Microsoft YaHei", "微软雅黑", "SimHei", "PingFang SC", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "sans-serif"])
	for t in TERRAIN_TEX:
		tile_tex[t] = _try_load(TERRAIN_TEX[t])
		if campaign_mode:
			var names: Array[String] = ["grass", "forest", "hill", "water", "mountain"]
			tile_tex[t] = _try_load("res://assets/demo/terrain_%s.png" % names[t])
	_build_ui()
	_new_game()


func _load_map_definition() -> bool:
	map_definition = DataContract.read("res://data/maps/south-road-demo.json")
	art_spec = DataContract.read("res://data/art-spec.json")
	if map_definition.is_empty() or art_spec.is_empty():
		return false
	if DataContract.cell(map_definition["grid_size"]) != Vector2i(COLS,ROWS) or int(map_definition["render_cell_size"]) != TILE:
		push_error("Battle adapter requires 12x10 grid and 48 logical pixels per cell")
		return false
	MAP_LAYOUT.assign(map_definition["layout"])
	DEMO_SPRITES = map_definition["sprite_bindings"]
	for symbol in map_definition["legend"]:
		var entry: Dictionary = map_definition["legend"][symbol]
		TERRAIN_COST[TERRAIN_CHARS[symbol]] = int(entry["movement_cost"])
		TERRAIN_DEF[TERRAIN_CHARS[symbol]] = int(entry["defense"])
	for unit in map_definition["units"]:
		UNIT_DEFS.append([unit["name"],unit["job"],unit["sprite_key"],int(unit["team"]),int(unit["hp"]),int(unit["attack"]),int(unit["defense"]),int(unit["movement"]),int(unit["range"][0]),int(unit["range"][1]),DataContract.cell(unit["cell"])])
	return true


func _try_load(path: String) -> Texture2D:
	if ResourceLoader.exists(path):
		return load(path) as Texture2D
	return null


func _new_game() -> void:
	terrain.clear()
	for row in MAP_LAYOUT:
		var line: Array = []
		for ch in row:
			line.append(TERRAIN_CHARS[ch])
		terrain.append(line)
	units.clear()
	for d in UNIT_DEFS:
		var u := Unit.new()
		u.name = d[0]
		u.job = d[1]
		u.sprite_key = d[2]
		u.team = d[3]
		u.max_hp = d[4]
		u.hp = d[4]
		u.atk = d[5]
		u.def = d[6]
		u.mov = d[7]
		u.rmin = d[8]
		u.rmax = d[9]
		u.cell = d[10]
		u.draw_pos = _cell_center(u.cell)
		u.tex = _try_load("res://assets/units/%s.png" % u.sprite_key)
		if campaign_mode:
			var sprite_name: String = DEMO_SPRITES[u.sprite_key]
			if not painted and sprite_name in ["dwarf", "dark_knight"]:
				sprite_name = "guard"
			u.tex = _try_load("res://assets/demo/%s%s/form_0000.png" % ["hd/" if painted else "", sprite_name])
			if painted:
				for i in 12:
					u.frames.append(_try_load("res://assets/demo/hd/%s/form_%04d.png" % [sprite_name,i]))
		units.append(u)
	turn = 1
	log_lines.clear()
	popups.clear()
	busy = false
	battle_menu_open = false
	if battle_menu:
		battle_menu.visible = false
	hover = units[0].cell
	ui_banner.visible = false
	btn_restart.visible = false
	_log("第 1 回合开始。方向键移动光标，Enter / Z 选择单位。")
	_set_state(State.PLAYER_IDLE)


# ---------------------------------------------------------------- UI

func _build_ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var root := Control.new()
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var theme := ArtTheme.create(font)
	theme.default_font_size = 16
	root.theme = theme
	layer.add_child(root)

	var panel := ColorRect.new()
	panel.color = Color("152a30")
	panel.position = Vector2(MAP_W, 0)
	panel.size = Vector2(PANEL_W, MAP_H + 80)
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(panel)

	var box := VBoxContainer.new()
	box.position = Vector2(MAP_W + 12, 12)
	box.size = Vector2(PANEL_W - 24, MAP_H + 56)
	box.add_theme_constant_override("separation", 10)
	root.add_child(box)

	var title := Label.new()
	title.text = "南侧道路 · 试玩战斗"
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color("ffd86b"))
	box.add_child(title)

	ui_turn = Label.new()
	box.add_child(ui_turn)
	ui_info = Label.new()
	ui_info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	ui_info.custom_minimum_size = Vector2(PANEL_W - 24, 150)
	box.add_child(ui_info)
	ui_terrain = Label.new()
	ui_terrain.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	ui_terrain.custom_minimum_size = Vector2(PANEL_W - 24, 40)
	box.add_child(ui_terrain)

	btn_wait = _button(box, "待机", _on_wait)
	btn_cancel = _button(box, "取消（右键）", _cancel)
	btn_end = _button(box, "结束回合", _on_end_turn)

	var help := Label.new()
	help.text = "方向键 / WASD：光标\nEnter / Z：确认\nEsc / X：取消  Tab：菜单\nSpace：待机；支持鼠标\n数值与敌军为试玩编排"
	help.add_theme_font_size_override("font_size", 13)
	help.add_theme_color_override("font_color", Color("a9b0c8"))
	box.add_child(help)

	var log_bg := ColorRect.new()
	log_bg.color = Color("102125")
	log_bg.position = Vector2(0, MAP_H)
	log_bg.size = Vector2(MAP_W, 80)
	log_bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(log_bg)
	ui_log = Label.new()
	ui_log.position = Vector2(8, MAP_H + 4)
	ui_log.size = Vector2(MAP_W - 16, 72)
	ui_log.add_theme_font_size_override("font_size", 14)
	root.add_child(ui_log)

	ui_banner = Label.new()
	ui_banner.position = Vector2(0, MAP_H / 2 - 60)
	ui_banner.size = Vector2(MAP_W, 80)
	ui_banner.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	ui_banner.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	ui_banner.add_theme_font_size_override("font_size", 40)
	ui_banner.add_theme_color_override("font_outline_color", Color.BLACK)
	ui_banner.add_theme_constant_override("outline_size", 8)
	ui_banner.visible = false
	root.add_child(ui_banner)

	btn_restart = Button.new()
	btn_restart.text = "重新开始"
	btn_restart.position = Vector2(MAP_W / 2 - 60, MAP_H / 2 + 30)
	btn_restart.size = Vector2(120, 36)
	btn_restart.focus_mode = Control.FOCUS_NONE
	btn_restart.pressed.connect(_on_restart_requested)
	btn_restart.visible = false
	root.add_child(btn_restart)

	battle_menu = PanelContainer.new()
	battle_menu.position = Vector2(128, 140)
	battle_menu.size = Vector2(320, 230)
	var menu_style := StyleBoxFlat.new()
	menu_style.bg_color = Color("172536")
	menu_style.border_color = Color("bc9b61")
	menu_style.set_border_width_all(2)
	menu_style.content_margin_left = 16
	menu_style.content_margin_right = 16
	menu_style.content_margin_top = 12
	menu_style.content_margin_bottom = 12
	battle_menu.add_theme_stylebox_override("panel", menu_style)
	root.add_child(battle_menu)
	var menu_box := VBoxContainer.new()
	menu_box.add_theme_constant_override("separation", 10)
	battle_menu.add_child(menu_box)
	var menu_title := Label.new()
	menu_title.text = "战斗菜单"
	menu_box.add_child(menu_title)
	for i in 3:
		var button := Button.new()
		button.focus_mode = Control.FOCUS_NONE
		button.pressed.connect(_choose_battle_menu.bind(i))
		menu_box.add_child(button)
		battle_menu_buttons.append(button)
	battle_menu.visible = false


func _button(parent: Control, text: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = text
	b.focus_mode = Control.FOCUS_NONE
	b.custom_minimum_size = Vector2(0, 34)
	b.pressed.connect(cb)
	parent.add_child(b)
	return b


func _log(msg: String) -> void:
	log_lines.append(msg)
	while log_lines.size() > 4:
		log_lines.pop_front()
	if ui_log:
		ui_log.text = "\n".join(log_lines)


func _banner(text: String, color: Color, sticky: bool) -> void:
	ui_banner.text = text
	ui_banner.add_theme_color_override("font_color", color)
	ui_banner.visible = true
	if not sticky:
		await get_tree().create_timer(0.9).timeout
		if state != State.GAME_OVER:
			ui_banner.visible = false


func _set_state(s: State) -> void:
	state = s
	_refresh_ui()
	queue_redraw()


func _refresh_ui() -> void:
	var side := "我方回合" if state != State.ENEMY_TURN else "敌军回合"
	ui_turn.text = "第 %d 回合 · %s" % [turn, side]
	btn_wait.visible = state == State.CHOOSE_ACTION
	btn_cancel.visible = state == State.UNIT_SELECTED or state == State.CHOOSE_ACTION
	btn_end.visible = state == State.PLAYER_IDLE or state == State.UNIT_SELECTED
	var u: Unit = selected
	if u == null and _in_bounds(hover):
		u = _unit_at(hover)
	if u:
		var team_name := "我方" if u.team == 0 else "敌方"
		var rng := str(u.rmax) if u.rmin == u.rmax else "%d-%d" % [u.rmin, u.rmax]
		ui_info.text = "%s【%s】%s\nHP  %d / %d\n攻击 %d   防御 %d\n移动 %d   射程 %s%s" % [
			u.name, u.job, team_name, u.hp, u.max_hp, u.atk, u.def, u.mov, rng,
			"\n（已行动）" if u.done and u.team == 0 else ""]
	else:
		var alive_p := units.filter(func(x): return x.team == 0).size()
		var alive_e := units.filter(func(x): return x.team == 1).size()
		ui_info.text = "我方：%d 人\n敌方：%d 人\n\n目标：击败全部敌人\n（%s 倒下则失败）" % [alive_p, alive_e, LEADER]
	if _in_bounds(hover):
		var t: int = _terrain_at(hover)
		ui_terrain.text = "地形：%s  防御+%d  移动消耗 %s" % [TERRAIN_NAME[t], TERRAIN_DEF[t], "—" if TERRAIN_COST[t] >= 99 else str(TERRAIN_COST[t])]
	else:
		ui_terrain.text = ""


# ---------------------------------------------------------------- Map helpers

func _in_bounds(c: Vector2i) -> bool:
	return c.x >= 0 and c.y >= 0 and c.x < COLS and c.y < ROWS


func _terrain_at(c: Vector2i) -> int:
	return terrain[c.y][c.x]


func _cell_center(c: Vector2i) -> Vector2:
	return Vector2(c.x * TILE + TILE / 2.0, c.y * TILE + TILE / 2.0)


func _unit_at(c: Vector2i) -> Unit:
	for u in units:
		if u.cell == c:
			return u
	return null


func _dist(a: Vector2i, b: Vector2i) -> int:
	return absi(a.x - b.x) + absi(a.y - b.y)


## Dijkstra/BFS flood fill with terrain cost. Allies can be passed through but not stopped on.
func _compute_reach(u: Unit) -> Dictionary:
	var dist := {u.cell: 0}
	var prev := {}
	var frontier: Array[Vector2i] = [u.cell]
	while not frontier.is_empty():
		var bi := 0
		for i in frontier.size():
			if dist[frontier[i]] < dist[frontier[bi]]:
				bi = i
		var c: Vector2i = frontier[bi]
		frontier.remove_at(bi)
		for d in DIRS:
			var n: Vector2i = c + d
			if not _in_bounds(n):
				continue
			var nd: int = dist[c] + TERRAIN_COST[_terrain_at(n)]
			if nd > u.mov:
				continue
			var occ := _unit_at(n)
			if occ != null and occ.team != u.team:
				continue
			if not dist.has(n) or nd < dist[n]:
				dist[n] = nd
				prev[n] = c
				frontier.append(n)
	var result := {}
	for c in dist:
		var occ := _unit_at(c)
		if occ == null or occ == u:
			result[c] = dist[c]
	reach_prev = prev
	return result


func _path_to(start: Vector2i, goal: Vector2i) -> Array[Vector2i]:
	var path: Array[Vector2i] = []
	var c := goal
	while c != start:
		path.push_front(c)
		if not reach_prev.has(c):
			break
		c = reach_prev[c]
	return path


func _targets_from(u: Unit, from: Vector2i) -> Array[Vector2i]:
	var out: Array[Vector2i] = []
	for o in units:
		if o.team != u.team:
			var d := _dist(from, o.cell)
			if d >= u.rmin and d <= u.rmax:
				out.append(o.cell)
	return out


# ---------------------------------------------------------------- Input

func _mouse_cell() -> Vector2i:
	var p := get_global_mouse_position()
	if p.x < 0 or p.y < 0:
		return Vector2i(-1, -1)
	return Vector2i(int(p.x) / TILE, int(p.y) / TILE)


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("demo_menu") and not busy:
		battle_menu_open = not battle_menu_open
		battle_menu_index = 0
		_update_battle_menu()
		get_viewport().set_input_as_handled()
		return
	var direction_value: Vector2i = Controls.direction(event)
	if battle_menu_open:
		if direction_value == Vector2i.UP or direction_value == Vector2i.DOWN:
			battle_menu_index = posmod(battle_menu_index + direction_value.y, 3)
			_update_battle_menu()
		elif event.is_action_pressed("demo_confirm"):
			_choose_battle_menu(battle_menu_index)
		elif event.is_action_pressed("demo_cancel"):
			battle_menu_open = false
			_update_battle_menu()
		get_viewport().set_input_as_handled()
		return
	if direction_value != Vector2i.ZERO:
		if not busy and state != State.GAME_OVER:
			hover = Vector2i(clampi(hover.x + direction_value.x, 0, COLS - 1), clampi(hover.y + direction_value.y, 0, ROWS - 1))
			_refresh_ui()
			queue_redraw()
		get_viewport().set_input_as_handled()
		return
	if event.is_action_pressed("demo_confirm"):
		if state == State.GAME_OVER:
			_on_restart_requested()
		else:
			_on_click(hover)
		get_viewport().set_input_as_handled()
		return
	if event.is_action_pressed("demo_wait"):
		_on_wait()
		get_viewport().set_input_as_handled()
		return
	if event.is_action_pressed("demo_cancel"):
		_cancel()
		get_viewport().set_input_as_handled()
		return
	if event is InputEventMouseMotion:
		var c := _mouse_cell()
		if c != hover:
			hover = c
			_refresh_ui()
			queue_redraw()
	elif event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if not mb.pressed:
			return
		if mb.button_index == MOUSE_BUTTON_LEFT:
			_on_click(_mouse_cell())
		elif mb.button_index == MOUSE_BUTTON_RIGHT:
			_cancel()
	elif event is InputEventKey:
		var k := event as InputEventKey
		if k.pressed and k.keycode == KEY_ESCAPE:
			_cancel()


func _on_click(c: Vector2i) -> void:
	if busy or battle_menu_open or not _in_bounds(c):
		return
	var clicked := _unit_at(c)
	match state:
		State.PLAYER_IDLE:
			if clicked and clicked.team == 0 and not clicked.done:
				_select(clicked)
		State.UNIT_SELECTED:
			if clicked and clicked.team == 0 and clicked != selected and not clicked.done:
				_select(clicked)
			elif move_range.has(c):
				_move_selected(c)
		State.CHOOSE_ACTION:
			if attack_cells.has(c):
				_player_attack(clicked)
			elif c == selected.cell:
				_on_wait()


func _update_battle_menu() -> void:
	battle_menu.visible = battle_menu_open
	var choices: Array[String] = ["结束我方回合", "返回城堡" if campaign_mode else "重新开始", "继续战斗"]
	for i in battle_menu_buttons.size():
		battle_menu_buttons[i].text = ("▶ " if i == battle_menu_index else "   ") + choices[i]


func _choose_battle_menu(index: int) -> void:
	if busy:
		return
	battle_menu_open = false
	_update_battle_menu()
	match index:
		0:
			if state == State.CHOOSE_ACTION:
				_cancel()
			_on_end_turn()
		1:
			if campaign_mode:
				leave_requested.emit()
			else:
				_new_game()


func _on_restart_requested() -> void:
	if busy:
		return
	if campaign_mode and state == State.GAME_OVER and last_result:
		leave_requested.emit()
	else:
		_new_game()


func _select(u: Unit) -> void:
	selected = u
	origin_cell = u.cell
	move_range = _compute_reach(u)
	attack_cells.clear()
	_set_state(State.UNIT_SELECTED)


func _move_selected(c: Vector2i) -> void:
	busy = true
	var path := _path_to(selected.cell, c)
	await _animate_move(selected, path)
	move_range.clear()
	attack_cells = _targets_from(selected, selected.cell)
	busy = false
	if attack_cells.is_empty():
		_log("%s 移动完毕。附近没有可攻击的敌人，点击「待机」。" % selected.name)
	else:
		_log("%s 移动完毕。点击红色格子中的敌人进行攻击。" % selected.name)
	_set_state(State.CHOOSE_ACTION)


func _cancel() -> void:
	if busy:
		return
	if state == State.CHOOSE_ACTION:
		selected.cell = origin_cell
		selected.draw_pos = _cell_center(origin_cell)
		_select(selected)
	elif state == State.UNIT_SELECTED:
		selected = null
		move_range.clear()
		_set_state(State.PLAYER_IDLE)


func _on_wait() -> void:
	if state != State.CHOOSE_ACTION or busy:
		return
	_finish_unit()


func _on_end_turn() -> void:
	if busy or state == State.GAME_OVER or state == State.ENEMY_TURN:
		return
	if state == State.UNIT_SELECTED:
		_cancel()
	_enemy_turn()


func _player_attack(target: Unit) -> void:
	busy = true
	await _attack(selected, target)
	busy = false
	if state != State.GAME_OVER:
		_finish_unit()


func _finish_unit() -> void:
	selected.done = true
	selected = null
	attack_cells.clear()
	move_range.clear()
	if units.filter(func(x): return x.team == 0 and not x.done).is_empty():
		_enemy_turn()
	else:
		_set_state(State.PLAYER_IDLE)


# ---------------------------------------------------------------- Combat / animation

func _animate_move(u: Unit, path: Array[Vector2i]) -> void:
	if path.is_empty():
		return
	var from := u.draw_pos
	u.walking = true
	var previous := u.cell
	for step in path:
		u.facing = step - previous
		var to := _cell_center(step)
		var tw := create_tween()
		tw.tween_method(_set_draw_pos.bind(u), from, to, 0.12)
		await tw.finished
		from = to
		previous = step
	u.walking = false
	u.cell = path[path.size() - 1]
	u.draw_pos = _cell_center(u.cell)


func _set_draw_pos(v: Vector2, u: Unit) -> void:
	u.draw_pos = v
	queue_redraw()


func _attack(a: Unit, t: Unit) -> void:
	var face_delta := t.cell - a.cell
	a.facing = Vector2i(signi(face_delta.x), 0) if absi(face_delta.x) > absi(face_delta.y) else Vector2i(0, signi(face_delta.y))
	var tdef: int = TERRAIN_DEF[_terrain_at(t.cell)]
	var dmg := maxi(1, a.atk - t.def - tdef + randi_range(-1, 2))
	var crit := randf() < 0.1
	if crit:
		dmg = dmg * 2
	# Lunge towards the target.
	var base := _cell_center(a.cell)
	var dir := (_cell_center(t.cell) - base).normalized() * 10.0
	var tw := create_tween()
	tw.tween_method(_set_draw_pos.bind(a), base, base + dir, 0.08)
	tw.tween_method(_set_draw_pos.bind(a), base + dir, base, 0.1)
	await tw.finished
	t.hp = maxi(0, t.hp - dmg)
	popups.append({"pos": _cell_center(t.cell) + Vector2(0, -16), "text": ("暴击！" if crit else "") + "-%d" % dmg,
		"color": Color("ffdf5a") if crit else Color.WHITE, "life": 0.9})
	_log("%s 攻击 %s，造成 %d 点伤害%s。" % [a.name, t.name, dmg, "（暴击）" if crit else ""])
	_refresh_ui()
	await get_tree().create_timer(0.35).timeout
	if t.hp <= 0:
		_log("%s 被击败了！" % t.name)
		units.erase(t)
		queue_redraw()
		_check_end()


func _check_end() -> void:
	var enemies := units.filter(func(x): return x.team == 1)
	var players := units.filter(func(x): return x.team == 0)
	var leader_alive := not units.filter(func(x): return x.team == 0 and x.name == LEADER).is_empty()
	if enemies.is_empty():
		_game_over(true)
	elif players.is_empty() or not leader_alive:
		_game_over(false)


func _game_over(win: bool) -> void:
	last_result = win
	selected = null
	move_range.clear()
	attack_cells.clear()
	_set_state(State.GAME_OVER)
	if win:
		_banner("胜利！敌军已被全部击败", Color("ffe27a"), true)
		_log("战斗胜利！")
	else:
		_banner("失败……%s 倒下了" % LEADER if units.filter(func(x): return x.team == 0).size() > 0 else "失败……全军覆没", Color("ff6b6b"), true)
		_log("战斗失败。")
	btn_restart.visible = true
	btn_restart.text = "结束试玩（Enter / Z）" if campaign_mode and win else "重新挑战（Enter / Z）"
	battle_finished.emit(win)


func _enemy_turn() -> void:
	selected = null
	move_range.clear()
	attack_cells.clear()
	busy = true
	_set_state(State.ENEMY_TURN)
	_log("—— 敌军回合 ——")
	await _banner("敌军回合", Color("ff8a8a"), false)
	var enemies: Array[Unit] = []
	for u in units:
		if u.team == 1:
			enemies.append(u)
	for e in enemies:
		if state == State.GAME_OVER:
			return
		if not units.has(e):
			continue
		await _enemy_act(e)
	if state == State.GAME_OVER:
		return
	turn += 1
	for u in units:
		u.done = false
	busy = false
	_log("第 %d 回合开始。" % turn)
	_set_state(State.PLAYER_IDLE)
	_banner("我方回合", Color("8ad0ff"), false)


func _enemy_act(e: Unit) -> void:
	var reach := _compute_reach(e)
	var players := units.filter(func(x): return x.team == 0)
	if players.is_empty():
		return
	var best_cell := Vector2i(-1, -1)
	var best_target: Unit = null
	var best_score := -INF
	for c in reach:
		for p in players:
			var d := _dist(c, p.cell)
			if d >= e.rmin and d <= e.rmax:
				var score: float = 100.0 - p.hp + (30.0 if p.name == LEADER else 0.0) + TERRAIN_DEF[_terrain_at(c)] * 2.0 - reach[c] * 0.1
				if score > best_score:
					best_score = score
					best_cell = c
					best_target = p
	if best_target == null:
		# Approach the nearest player.
		var best_d := 9999
		for c in reach:
			for p in players:
				var d := _dist(c, p.cell) * 10 + int(reach[c])
				if d < best_d:
					best_d = d
					best_cell = c
	if best_cell != Vector2i(-1, -1) and best_cell != e.cell:
		await _animate_move(e, _path_to(e.cell, best_cell))
	if best_target != null and units.has(best_target):
		await _attack(e, best_target)
	else:
		await get_tree().create_timer(0.15).timeout


# ---------------------------------------------------------------- Drawing

func _process(delta: float) -> void:
	if popups.is_empty():
		return
	for p in popups:
		p["life"] -= delta
		p["pos"] += Vector2(0, -30 * delta)
	popups = popups.filter(func(p): return p["life"] > 0)
	queue_redraw()


func _draw() -> void:
	if painted:
		draw_texture_rect(battlefield, Rect2(0,0,MAP_W,MAP_H), false)
	else:
		for y in ROWS:
			for x in COLS:
				_draw_tile(Vector2i(x, y))
	for y in ROWS + 1:
		draw_line(Vector2(0, y * TILE), Vector2(MAP_W, y * TILE), Color(0.1, 0.2, 0.15, 0.12))
	for x in COLS + 1:
		draw_line(Vector2(x * TILE, 0), Vector2(x * TILE, MAP_H), Color(0.1, 0.2, 0.15, 0.12))

	for c in move_range:
		draw_rect(_cell_rect(c), Color(0.3, 0.6, 1.0, 0.38))
	for c in attack_cells:
		draw_rect(_cell_rect(c), Color(1.0, 0.25, 0.2, 0.45))
		draw_rect(_cell_rect(c, 1.0), Color(1, 0.4, 0.3), false, 2.0)

	for u in units:
		_draw_unit(u)

	if _in_bounds(hover) and state != State.ENEMY_TURN:
		draw_rect(_cell_rect(hover, 1.0), Color("ffe66b"), false, 2.0)
	if selected:
		draw_rect(_cell_rect(selected.cell, 3.0), Color.WHITE, false, 2.0)

	for p in popups:
		draw_string(font, p["pos"] - Vector2(30, 0), p["text"], HORIZONTAL_ALIGNMENT_CENTER, 60, 18, p["color"])


func _cell_rect(c: Vector2i, inset := 0.0) -> Rect2:
	return Rect2(Vector2(c * TILE) + Vector2(inset, inset), Vector2(TILE - inset * 2, TILE - inset * 2))


func _draw_tile(c: Vector2i) -> void:
	var t: int = _terrain_at(c)
	var r := _cell_rect(c)
	var tex: Texture2D = tile_tex.get(t)
	if tex:
		draw_texture_rect(tex, r, false)
		return
	draw_rect(r, TERRAIN_COLOR[t])
	var o := Vector2(c * TILE)
	match t:
		Terrain.GRASS:
			if (c.x * 7 + c.y * 3) % 4 == 0:
				draw_line(o + Vector2(12, 30), o + Vector2(14, 24), Color("7cc062"), 2)
				draw_line(o + Vector2(30, 18), o + Vector2(32, 12), Color("7cc062"), 2)
		Terrain.FOREST:
			for p in [Vector2(14, 30), Vector2(32, 22), Vector2(22, 40)]:
				draw_colored_polygon(PackedVector2Array([o + p + Vector2(0, -14), o + p + Vector2(-9, 4), o + p + Vector2(9, 4)]), Color("1d4a22"))
		Terrain.HILL:
			draw_arc(o + Vector2(24, 36), 16, PI, TAU, 12, Color("c2ad6a"), 3)
		Terrain.WATER:
			for i in 3:
				draw_line(o + Vector2(8, 12 + i * 12), o + Vector2(20, 12 + i * 12), Color("8db8ea"), 2)
				draw_line(o + Vector2(26, 18 + i * 12), o + Vector2(40, 18 + i * 12), Color("8db8ea"), 2)
		Terrain.MOUNTAIN:
			draw_colored_polygon(PackedVector2Array([o + Vector2(24, 6), o + Vector2(4, 42), o + Vector2(44, 42)]), Color("4d4542"))
			draw_colored_polygon(PackedVector2Array([o + Vector2(24, 6), o + Vector2(17, 18), o + Vector2(31, 18)]), Color("eeeeee"))


func _draw_unit(u: Unit) -> void:
	var center := u.draw_pos
	var dim := u.done and u.team == 0
	if u.tex:
		var texture := u.tex
		if not u.frames.is_empty():
			var row := 3 if u.facing == Vector2i.RIGHT else (2 if u.facing == Vector2i.LEFT else (1 if u.facing == Vector2i.UP else 0))
			texture = u.frames[row*3+(int(Time.get_ticks_msec()/(float(art_spec["sprite"]["frame_seconds"])*1000.0))%3 if u.walking else 0)]
		var source_size := Vector2(texture.get_size())
		var factor := minf((TILE - 4.0) / source_size.x, (TILE - 4.0) / source_size.y)
		var size := source_size * factor
		if painted:
			size = Vector2(DataContract.cell(art_spec["sprite"]["battle_draw_size"]))
			draw_circle(center+Vector2(0,15), 10, Color(0.05,0.1,0.08,0.2))
			draw_texture_rect(texture, Rect2(center+Vector2(DataContract.cell(art_spec["sprite"]["battle_draw_offset"])),size), false, Color(0.55,0.55,0.55) if dim else Color.WHITE)
		else:
			draw_texture_rect(texture, Rect2(center-size/2,size), false, Color(0.55,0.55,0.55) if dim else Color.WHITE)
	else:
		var body := Color("3f7fe0") if u.team == 0 else Color("d64545")
		if dim:
			body = body.darkened(0.5)
		draw_circle(center + Vector2(0, 3), 17, Color(0, 0, 0, 0.35))
		draw_circle(center, 17, body)
		draw_arc(center, 17, 0, TAU, 24, Color.WHITE if u.team == 0 else Color("ffd0d0"), 2)
		draw_string(font, center + Vector2(-17, 7), u.name.substr(0, 1), HORIZONTAL_ALIGNMENT_CENTER, 34, 18, Color.WHITE)
	var w := TILE - 10.0
	var bar := Rect2(center + Vector2(-w / 2, TILE / 2.0 - 7), Vector2(w, 4))
	draw_rect(bar, Color(0, 0, 0, 0.7))
	var ratio := float(u.hp) / u.max_hp
	var col := Color("5ee05e") if ratio > 0.5 else (Color("f0c040") if ratio > 0.25 else Color("f05050"))
	draw_rect(Rect2(bar.position, Vector2(w * ratio, 4)), col)
