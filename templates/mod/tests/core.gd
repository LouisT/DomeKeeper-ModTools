extends SceneTree

const ModMain = preload("../mod_main.gd")

# Instantiate the mod entry point and report whether Godot can use it as a node
func _initialize() -> void:
	var instance = ModMain.new()
	var ok := instance is Node
	instance.free()
	print("Mod entry point ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
