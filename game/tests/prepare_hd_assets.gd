extends SceneTree
## Deterministic packaging: split generated atlases and align animation feet.

const NAMES := ["hero", "knight", "archer", "mentor", "guard", "enemy", "dwarf", "dark_knight"]
const FRAME_SIZE := 256
const BASELINE := 244
const BattleTemplate = preload("res://scripts/main.gd")

func _initialize() -> void:
	prepare.call_deferred()

func prepare() -> void:
	var source := ProjectSettings.globalize_path("res://../art/hd-demo")
	var target := ProjectSettings.globalize_path("res://assets/demo/hd")
	DirAccess.make_dir_recursive_absolute(target)
	var manifest_path := "res://assets/demo/pack.json"
	var manifest: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(manifest_path))
	for name in NAMES:
		var atlas := Image.load_from_file(source.path_join(name + "-sheet.png"))
		if atlas == null or atlas.is_empty():
			push_error("Missing HD atlas: " + name)
			quit(1)
			return
		atlas.convert(Image.FORMAT_RGBA8)
		var cells: Array[Image] = []
		var bounds: Array[Rect2i] = []
		var tallest := 1
		var widest := 1
		for row in 4:
			for col in 3:
				var x0 := roundi(float(col) * atlas.get_width() / 3.0)
				var x1 := roundi(float(col + 1) * atlas.get_width() / 3.0)
				var y0 := roundi(float(row) * atlas.get_height() / 4.0)
				var y1 := roundi(float(row + 1) * atlas.get_height() / 4.0)
				var cell := atlas.get_region(Rect2i(x0, y0, x1-x0, y1-y0))
				var box := alpha_bounds(cell)
				if box.size.x < 8 or box.size.y < 8:
					push_error("Empty HD animation cell: %s %d" % [name, cells.size()])
					quit(1)
					return
				cells.append(cell)
				bounds.append(box)
				tallest = maxi(tallest, box.size.y)
				widest = maxi(widest, box.size.x)
		var factor := minf(224.0 / tallest, 236.0 / widest)
		var directory := target.path_join(name)
		DirAccess.make_dir_recursive_absolute(directory)
		for index in cells.size():
			var cut := cells[index].get_region(bounds[index])
			cut.resize(maxi(1, roundi(cut.get_width()*factor)), maxi(1, roundi(cut.get_height()*factor)), Image.INTERPOLATE_LANCZOS)
			var frame := Image.create(FRAME_SIZE, FRAME_SIZE, false, Image.FORMAT_RGBA8)
			frame.fill(Color.TRANSPARENT)
			frame.blit_rect(cut, Rect2i(Vector2i.ZERO, cut.get_size()), Vector2i((FRAME_SIZE-cut.get_width())/2, BASELINE-cut.get_height()))
			frame.save_png(directory.path_join("form_%04d.png" % index))
		manifest["sprites"][name] = {"canvas": {"width": FRAME_SIZE, "height": FRAME_SIZE, "anchor": [128, BASELINE]}, "form_count": 12, "world_scale": 0.14, "asset_path": "hd/"+name, "animations": [], "art_source": name+"-sheet.png"}
	for name in ["castle-interior", "castle-exterior", "terrain-atlas", "portraits"]:
		var path := source.path_join(name+".png")
		if not FileAccess.file_exists(path):
			push_error("Missing HD artwork: " + path)
			quit(1)
			return
		DirAccess.copy_absolute(path, target.path_join(name+".png"))
	# Assemble terrain from the actual rules; generated whole-map concept art can drift.
	var terrain_atlas := Image.load_from_file(source.path_join("terrain-atlas.png"))
	terrain_atlas.convert(Image.FORMAT_RGBA8)
	var tile_images: Array[Image] = []
	for i in 6:
		var cell := terrain_atlas.get_region(Rect2i((i%3)*terrain_atlas.get_width()/3,(i/3)*terrain_atlas.get_height()/2,terrain_atlas.get_width()/3,terrain_atlas.get_height()/2))
		cell.resize(128,128,Image.INTERPOLATE_LANCZOS)
		tile_images.append(cell)
	var field := Image.create(BattleTemplate.COLS*128, BattleTemplate.ROWS*128, false, Image.FORMAT_RGBA8)
	var mapping := {".":0,"f":1,"h":2,"w":3,"m":4}
	for y in BattleTemplate.ROWS:
		for x in BattleTemplate.COLS:
			var index: int = mapping[BattleTemplate.MAP_LAYOUT[y][x]]
			if index == 0 and (x*7+y*3)%4 == 0:
				index = 5
			field.blit_rect(tile_images[index],Rect2i(0,0,128,128),Vector2i(x*128,y*128))
	if field.get_pixel(64,64).a < 0.99:
		push_error("Terrain assembly produced an empty image")
		quit(1)
		return
	field.save_png(target.path_join("battle-ground.png"))
	manifest["terrain_layout"] = BattleTemplate.MAP_LAYOUT
	manifest["art_edition"] = "hd-painted-v1"
	manifest["identity_note"] = "Redrawn demo character designs; not verified original identities."
	var file := FileAccess.open(manifest_path, FileAccess.WRITE)
	file.store_string(JSON.stringify(manifest, "\t") + "\n")
	file.close()
	print("HD_ASSET_PACK: PASSED (8 characters, 96 aligned frames, exact terrain layout)")
	quit()

func alpha_bounds(image: Image) -> Rect2i:
	var left := image.get_width()
	var top := image.get_height()
	var right := -1
	var bottom := -1
	for y in image.get_height():
		for x in image.get_width():
			if image.get_pixel(x,y).a > 0.12:
				left = mini(left,x)
				right = maxi(right,x)
				top = mini(top,y)
				bottom = maxi(bottom,y)
	return Rect2i(left,top,maxi(0,right-left+1),maxi(0,bottom-top+1))
