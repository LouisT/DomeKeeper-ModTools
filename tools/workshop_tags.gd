extends SceneTree


class TagUpdate extends RefCounted:
	const APP_ID := 1637320
	const STEAM_OK := 1
	const TIMEOUT_MS := 12000

	var _tree: SceneTree
	var _steam: Object

	# Use the supplied scene tree for timers and the Steam binding for Workshop calls
	func _init(tree: SceneTree, steam: Object) -> void:
		_tree = tree
		_steam = steam

	# Wait for the exact query or submission result while pumping Steam callbacks
	func _wait(state: Dictionary) -> bool:
		var deadline := Time.get_ticks_msec() + TIMEOUT_MS
		while not state.has("result") and Time.get_ticks_msec() < deadline:
			_steam.run_callbacks()
			if not state.has("result"):
				await _tree.create_timer(0.025).timeout
		return state.get("result", -1) == STEAM_OK

	# Read current regular tags and verify the item and the signed-in owner
	func read_tags(id: int) -> Dictionary:
		var handle: int = _steam.createQueryUGCDetailsRequest([id])
		if handle == -1 or handle == 0:
			return {"error": "Steam could not start the Workshop item query"}
		# Require fresh metadata before merging tags so an older list cannot overwrite recent edits
		if not _steam.setAllowCachedResponse(handle, 0):
			_steam.releaseQueryUGCRequest(handle)
			return {"error": "Steam could not request fresh Workshop metadata"}
		var state := {}
		# Ignore callbacks for other queries sharing the same Steam signal
		var callback := func(query: int, result: int, count: int, _total: int, cached: bool, _cursor: String):
			if query == handle:
				state.merge({"result": result, "count": count, "cached": cached})
		_steam.ugc_query_completed.connect(callback)
		_steam.sendQueryUGCRequest(handle)
		var ok := await _wait(state)
		_steam.ugc_query_completed.disconnect(callback)
		var response := {"error": "Steam did not return one fresh Workshop item (result %s)" % str(state.get("result", "timeout"))}
		# Read details only for a single fresh result and release the handle on every outcome
		if ok and state["count"] == 1 and not state["cached"]:
			response = _read_one(handle, id)
		_steam.releaseQueryUGCRequest(handle)
		return response

	# Fail closed if the result cannot identify the published item and its owner
	func _read_one(handle: int, id: int) -> Dictionary:
		var info: Dictionary = _steam.getQueryUGCResult(handle, 0)
		# Verify the item, game and result status before checking the signed-in account
		if info.get("file_id") != id or info.get("consumer_app_id") != APP_ID or info.get("result", STEAM_OK) != STEAM_OK:
			return {"error": "Steam returned a different item, another app, or a failed result"}
		if info.get("steam_id_owner") != _steam.getSteamID():
			return {"error": "The signed-in Steam account does not own this Workshop item"}
		var tags: Array[String] = []
		var count: int = _steam.getQueryUGCNumTags(handle, 0)
		# Reject a zero count that contradicts the raw tag list
		if count < 0 or (count == 0 and not String(info.get("tags", "")).is_empty()):
			return {"error": "Steam did not return the existing tags; refusing to replace them"}
		for index in range(count):
			var tag: String = _steam.getQueryUGCTag(handle, 0, index)
			if tag.is_empty():
				return {"error": "Steam did not return every existing tag; refusing to replace them"}
			tags.append(tag)
		return {"tags": tags}

	# Preserve the spelling, order, and membership of all existing tags
	static func merge_tags(existing: Array, requested: Array) -> Array:
		var combined := existing.duplicate()
		var seen := {}
		for tag: String in existing:
			seen[tag.to_lower()] = true
		# Compare names case-insensitively and keep the first spelling of each new tag
		for tag: String in requested:
			if not seen.has(tag.to_lower()):
				combined.append(tag)
				seen[tag.to_lower()] = true
		return combined

	# Submit only regular tags and verify Steam reports the complete intended tag set
	func run(id: int, requested: Array, apply: bool) -> bool:
		var before := await read_tags(id)
		if before.has("error"):
			printerr(before["error"])
			return false
		var existing: Array = before["tags"]
		var updated := merge_tags(existing, requested)
		print("Workshop item ", id, "\nCurrent tags: ", JSON.stringify(existing), "\nProposed tags: ", JSON.stringify(updated))
		if not apply:
			print("Dry run. Nothing sent to Steam for publication.")
			return true
		if existing == updated:
			print("Already up to date. No update submitted.")
			return true

		var handle: int = _steam.startItemUpdate(APP_ID, id)
		# Stop before submission if the update handle or tag assignment failed
		if handle == -1 or handle == 0 or not _steam.setItemTags(handle, updated):
			printerr("Steam rejected the tag-only update before submission")
			return false
		var state := {}
		# Capture the result and agreement flag only for the requested item
		var callback := func(result: int, agreement: bool, item: int):
			if item == id:
				state.merge({"result": result, "agreement": agreement})
		_steam.item_updated.connect(callback)
		_steam.submitItemUpdate(handle, "")
		var ok := await _wait(state)
		_steam.item_updated.disconnect(callback)
		if not ok or state.get("agreement", false):
			printerr("Steam did not confirm the update (result %s). Check any Workshop agreement and run a dry run before retrying." % str(state.get("result", "timeout")))
			return false
		# Allow time for the Workshop to reflect a successful update before failing verification
		for attempt in range(3):
			var after := await read_tags(id)
			if after.has("tags"):
				var observed: Array = after["tags"].duplicate()
				var expected := updated.duplicate()
				# Compare sorted copies so Steam can reorder tags without changing the result
				observed.sort()
				expected.sort()
				if observed == expected:
					print("Verified live Workshop tags: ", JSON.stringify(after["tags"]))
					return true
			if attempt < 2:
				await _tree.create_timer(1.0).timeout
		printerr("Steam accepted the update but a fresh read did not confirm the intended tags. Run a dry run before retrying.")
		return false


# Initialize the bundled Steam API without loading any Dome Keeper gameplay or account files
func _initialize() -> void:
	_run.call_deferred()


# Use the signed-in desktop Steam account only, and always shut down the API after the request
func _run() -> void:
	var steam := Engine.get_singleton("Steam") if Engine.has_singleton("Steam") else null
	if steam == null or not steam.has_method("getQueryUGCTag"):
		printerr("Use the Steam-enabled Dome Keeper editor installed by make setup")
		quit(1)
		return
	var request: Variant = JSON.parse_string(FileAccess.get_file_as_string("res://request.json"))
	if not request is Dictionary:
		printerr("No Workshop tag request found")
		quit(1)
		return
	var init: Dictionary = steam.steamInitEx(TagUpdate.APP_ID, false)
	if init.get("status", -1) != 0:
		printerr("Steam initialization failed. Open the Steam desktop client and sign in. ", init.get("verbal", ""))
		quit(1)
		return
	if not steam.loggedOn() or steam.getSteamID() == 0:
		steam.steamShutdown()
		printerr("Steam is not signed in")
		quit(1)
		return
	var client := TagUpdate.new(self, steam)
	var ok := await client.run(int(request["id"]), request["tags"], request["apply"])
	steam.steamShutdown()
	quit(0 if ok else 1)
