extends Node

# Defer the check until the autoloads have entered the scene tree
func _ready() -> void:
	call_deferred("check_mod")

# Verify that Mod Loader created the selected mod node in the running game
func check_mod() -> void:
	var mod_id := ""
	# Read the expected loader ID from the arguments supplied by the smoke runner
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--dk-mod-id="):
			mod_id = arg.trim_prefix("--dk-mod-id=")
	# Require an explicit ID so the loader node itself cannot satisfy the check
	var loaded := not mod_id.is_empty() and has_node("/root/ModLoader/" + mod_id)
	print("MOD_TEST ", "PASS " if loaded else "FAIL ", "Mod Loader initialized ", mod_id)
	get_tree().quit(0 if loaded else 1)
