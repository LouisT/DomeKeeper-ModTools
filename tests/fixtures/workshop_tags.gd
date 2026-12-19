extends SceneTree

const TagUpdate = preload("res://workshop_tags.gd").TagUpdate
const ITEM := 3851518934


class FakeSteam extends RefCounted:
	signal ugc_query_completed(handle, result, count, total, cached, cursor)
	signal item_updated(result, agreement, id)

	var tags := ["Co-op", "Strategy"]
	var calls: Array[String] = []
	var released := 0
	var wrong_owner := false
	var incomplete_tags := false

	# Return a known handle for the simulated item query
	func createQueryUGCDetailsRequest(_ids):
		return 12

	# Accept only requests for fresh Workshop metadata
	func setAllowCachedResponse(_handle, age):
		return age == 0

	# Emit an unrelated result first to test query handle filtering
	func sendQueryUGCRequest(handle):
		ugc_query_completed.emit(999, 1, 1, 1, false, "")
		ugc_query_completed.emit(handle, 1, 1, 1, false, "")

	# Return the requested item with either the signed-in owner or a different account
	func getQueryUGCResult(_handle, _index):
		return {"result": 1, "file_id": ITEM, "consumer_app_id": 1637320, "steam_id_owner": 8 if wrong_owner else 7}

	# Identify the simulated signed-in account
	func getSteamID():
		return 7

	# Report the full tag count even when a later read will fail
	func getQueryUGCNumTags(_handle, _index):
		return tags.size()

	# Simulate missing tag data on demand
	func getQueryUGCTag(_handle, _index, index):
		return "" if incomplete_tags else tags[index]

	# Count released handles to catch leaks on success and error paths
	func releaseQueryUGCRequest(_handle):
		released += 1
		return true

	# Record an update only for the expected game and item
	func startItemUpdate(app, id):
		if app != 1637320 or id != ITEM:
			return -1
		calls.append("start")
		return 13

	# Replace the simulated tag list so verification sees the submitted values
	func setItemTags(_handle, updated):
		calls.append("tags")
		tags.assign(updated)
		return true

	# Record the submission and report success without a pending agreement
	func submitItemUpdate(_handle, _note):
		calls.append("submit")
		item_updated.emit(1, false, ITEM)

	# Leave callback processing empty because the fake signals fire synchronously
	func run_callbacks():
		pass


# Start the asynchronous checks once the scene tree can process callbacks
func _initialize() -> void:
	_run.call_deferred()


# Check previews, repeated updates and invalid metadata without contacting Steam
func _run() -> void:
	var steam := FakeSteam.new()
	var client := TagUpdate.new(self, steam)
	# A preview must release its query without changing the item
	var ok := await client.run(ITEM, ["v5"], false)
	ok = ok and steam.calls.is_empty() and steam.tags == ["Co-op", "Strategy"] and steam.released == 1
	# Expect a single submission and a fresh verification query for both spellings of the tag
	var applied := await client.run(ITEM, ["v5", "V5"], true)
	ok = ok and applied and steam.calls == ["start", "tags", "submit"]
	ok = ok and steam.tags == ["Co-op", "Strategy", "v5"] and steam.released == 3
	steam.calls.clear()
	# Repeating the same tag with different casing must skip the update
	var replay := await client.run(ITEM, ["V5"], true)
	ok = ok and replay and steam.calls.is_empty()
	# Reject the wrong owner and incomplete tag reads before opening an update
	steam.wrong_owner = true
	var wrong_owner := await client.run(ITEM, ["v5", "other"], true)
	steam.wrong_owner = false
	steam.incomplete_tags = true
	var incomplete := await client.run(ITEM, ["v5", "other"], true)
	# Check that both failures released their handles and left the update log empty
	ok = ok and not wrong_owner and not incomplete and steam.calls.is_empty() and steam.released == 6
	print("Workshop tags mock ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
