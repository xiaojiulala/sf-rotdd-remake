extends RefCounted
## Shared painted-edition interface: midnight blue, warm ivory, brushed gold.

static func panel() -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = Color("152a30")
	style.border_color = Color("c6a66b")
	style.set_border_width_all(2)
	style.set_corner_radius_all(7)
	style.shadow_color = Color(0,0,0,0.35)
	style.shadow_size = 8
	style.content_margin_left = 18
	style.content_margin_right = 18
	style.content_margin_top = 12
	style.content_margin_bottom = 12
	return style

static func create(font: Font) -> Theme:
	var theme := Theme.new()
	theme.default_font = font
	theme.default_font_size = 17
	theme.set_color("font_color", "Label", Color("f5ecd7"))
	theme.set_stylebox("panel", "PanelContainer", panel())
	for state in ["normal", "hover", "pressed", "disabled", "focus"]:
		var style := panel()
		style.set_border_width_all(1)
		style.shadow_size = 0
		style.content_margin_top = 6
		style.content_margin_bottom = 6
		style.bg_color = Color("294449") if state == "hover" or state == "pressed" else Color("1d3439")
		style.border_color = Color("ddbc7d") if state == "hover" else Color("736847")
		theme.set_stylebox(state, "Button", style)
		theme.set_color("font_"+state+"_color", "Button", Color("8a918a") if state == "disabled" else Color("f6e5bd"))
	theme.set_color("font_color", "Button", Color("f6e5bd"))
	return theme
