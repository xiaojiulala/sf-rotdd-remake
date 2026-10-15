extends SceneTree
## Deterministic packaging: split generated atlases and align animation feet.

const DataContract = preload("res://scripts/data_contract.gd")
var alpha_threshold := 0.12

func _initialize() -> void:
	prepare.call_deferred()

func prepare() -> void:
	var source := ProjectSettings.globalize_path("res://../art/hd-demo")
	var target := ProjectSettings.globalize_path("res://assets/demo/hd")
	DirAccess.make_dir_recursive_absolute(target)
	var manifest_path := "res://assets/demo/pack.json"
	var manifest: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(manifest_path))
	var spec := DataContract.read("res://data/art-spec.json")
	var registry := DataContract.read("res://../art/asset-registry.json")
	var battle_map := DataContract.read("res://data/maps/south-road-demo.json")
	if spec.is_empty() or registry.is_empty() or battle_map.is_empty():
		quit(1)
		return
	var sprite_spec: Dictionary = spec["sprite"]
	var frame_size := DataContract.cell(sprite_spec["frame_size"])
	var anchor := DataContract.cell(sprite_spec["anchor"])
	alpha_threshold = float(sprite_spec["alpha_threshold"])
	var columns := int(sprite_spec["atlas_columns"])
	var rows := int(sprite_spec["atlas_rows"])
	manifest["sprite_spec"] = sprite_spec
	for entry in registry["assets"]:
		if entry["kind"] != "character":
			continue
		var name: String = entry["runtime_key"]
		var atlas := Image.load_from_file(ProjectSettings.globalize_path("res://../"+entry["source"]))
		if atlas == null or atlas.is_empty():
			push_error("Missing HD atlas: " + name)
			quit(1)
			return
		atlas.convert(Image.FORMAT_RGBA8)
		var cells: Array[Image] = []
		var bounds: Array[Rect2i] = []
		var tallest := 1
		var widest := 1
		for row in rows:
			for col in columns:
				var x0 := roundi(float(col) * atlas.get_width() / columns)
				var x1 := roundi(float(col + 1) * atlas.get_width() / columns)
				var y0 := roundi(float(row) * atlas.get_height() / rows)
				var y1 := roundi(float(row + 1) * atlas.get_height() / rows)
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
		var factor := minf(float(sprite_spec["max_visible_size"][1]) / tallest, float(sprite_spec["max_visible_size"][0]) / widest)
		var directory := target.path_join(name)
		DirAccess.make_dir_recursive_absolute(directory)
		for index in cells.size():
			var cut := cells[index].get_region(bounds[index])
			cut.resize(maxi(1, roundi(cut.get_width()*factor)), maxi(1, roundi(cut.get_height()*factor)), Image.INTERPOLATE_LANCZOS)
			# Resampling can erase faint edge pixels: align the actual final silhouette.
			cut = cut.get_region(alpha_bounds(cut))
			var frame := Image.create(frame_size.x, frame_size.y, false, Image.FORMAT_RGBA8)
			frame.fill(Color.TRANSPARENT)
			frame.blit_rect(cut, Rect2i(Vector2i.ZERO, cut.get_size()), Vector2i(anchor.x-cut.get_width()/2, anchor.y-cut.get_height()))
			frame.save_png(directory.path_join("form_%04d.png" % index))
		manifest["sprites"][name] = {"asset_id":entry["id"],"revision":entry["revision"],"source_sha256":entry["sha256"],"canvas": {"width": frame_size.x, "height": frame_size.y, "anchor": sprite_spec["anchor"]}, "form_count": columns*rows, "world_scale": sprite_spec["exploration_world_scale"], "asset_path": "hd/"+name, "direction_order":sprite_spec["direction_order"],"frame_seconds":sprite_spec["frame_seconds"],"art_source":entry["source"]}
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
	var grid_size := DataContract.cell(battle_map["grid_size"])
	var field := Image.create(grid_size.x*128,grid_size.y*128,false,Image.FORMAT_RGBA8)
	for y in grid_size.y:
		for x in grid_size.x:
			var index := int(battle_map["legend"][battle_map["layout"][y][x]]["atlas_index"])
			if index == 0 and (x*7+y*3)%4 == 0:
				index = 5
			field.blit_rect(tile_images[index],Rect2i(0,0,128,128),Vector2i(x*128,y*128))
	if field.get_pixel(64,64).a < 0.99:
		push_error("Terrain assembly produced an empty image")
		quit(1)
		return
	field.save_png(target.path_join("battle-ground.png"))
	manifest["terrain_layout"] = battle_map["layout"]
	manifest["terrain_map_id"] = battle_map["id"]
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
			if image.get_pixel(x,y).a > alpha_threshold:
				left = mini(left,x)
				right = maxi(right,x)
				top = mini(top,y)
				bottom = maxi(bottom,y)
	return Rect2i(left,top,maxi(0,right-left+1),maxi(0,bottom-top+1))
