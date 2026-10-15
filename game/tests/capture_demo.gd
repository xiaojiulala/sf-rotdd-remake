extends SceneTree

func _initialize() -> void:
	_capture.call_deferred()

func _capture() -> void:
	var chapter: Node2D = load("res://scenes/chapter.tscn").instantiate()
	chapter.save_path = ProjectSettings.globalize_path("res://../out/capture-save.json")
	root.add_child(chapter)
	for i in 4:
		await process_frame
	chapter.mode = chapter.Mode.EXPLORE
	chapter._refresh_ui()
	chapter.queue_redraw()
	await process_frame
	await RenderingServer.frame_post_draw
	var directory := ProjectSettings.globalize_path("res://../out/hd-demo-screens" if chapter.painted else "res://../out/demo-screens")
	DirAccess.make_dir_recursive_absolute(directory)
	root.get_texture().get_image().save_png(directory.path_join("castle.png"))
	chapter.debug_boundaries = true
	chapter.queue_redraw()
	await process_frame
	await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png(directory.path_join("boundaries.png"))
	chapter.debug_boundaries = false
	chapter.queue_redraw()
	var lines: Array[String] = ["队长\n先去城堡向长者了解任务，再带伙伴出城。"]
	chapter._show_dialogue(lines)
	await process_frame
	await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png(directory.path_join("dialogue.png"))
	chapter.mode = chapter.Mode.EXPLORE
	chapter.player_cell = Vector2i(30,13)
	chapter.draw_position = chapter._feet(chapter.player_cell)
	chapter._update_camera()
	chapter._refresh_ui()
	chapter.queue_redraw()
	await process_frame
	await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png(directory.path_join("interior.png"))
	chapter._interact()
	await process_frame
	await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png(directory.path_join("mentor.png"))
	chapter._start_battle()
	await process_frame
	await RenderingServer.frame_post_draw
	root.get_texture().get_image().save_png(directory.path_join("battle.png"))
	chapter.queue_free()
	await process_frame
	DirAccess.remove_absolute(ProjectSettings.globalize_path("res://../out/capture-save.json"))
	print("DEMO_SCREENSHOTS: " + directory)
	quit()
