extends RefCounted
## Engine adapter for portable versioned JSON definitions.

static func read(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		push_error("Missing data definition: " + path)
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary or parsed.get("schema_version",0) != 1:
		push_error("Invalid or unsupported data definition: " + path)
		return {}
	return parsed

static func cell(value: Array) -> Vector2i:
	return Vector2i(int(value[0]),int(value[1]))

static func rectangle(value: Array) -> Rect2i:
	return Rect2i(int(value[0]),int(value[1]),int(value[2]),int(value[3]))
