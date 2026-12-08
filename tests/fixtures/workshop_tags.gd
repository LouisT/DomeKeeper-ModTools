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

	func createQueryUGCDetailsRequest(_ids):
		return 12

	func setAllowCachedResponse(_handle, age):
		return age == 0

	func sendQueryUGCRequest(handle):
		ugc_query_completed.emit(999, 1, 1, 1, false, "")
		ugc_query_completed.emit(handle, 1, 1, 1, false, "")

	func getQueryUGCResult(_handle, _index):
		return {"result": 1, "file_id": ITEM, "consumer_app_id": 1637320, "steam_id_owner": 8 if wrong_owner else 7}

	func getSteamID():
		return 7

	func getQueryUGCNumTags(_handle, _index):
		return tags.size()

	func getQueryUGCTag(_handle, _index, index):
		return "" if incomplete_tags else tags[index]

	func releaseQueryUGCRequest(_handle):
		released += 1
		return true

	func startItemUpdate(app, id):
		if app != 1637320 or id != ITEM:
			return -1
		calls.append("start")
		return 13

	func setItemTags(_handle, updated):
		calls.append("tags")
		tags.assign(updated)
		return true

	func submitItemUpdate(_handle, _note):
		calls.append("submit")
		item_updated.emit(1, false, ITEM)

	func run_callbacks():
		pass


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var steam := FakeSteam.new()
	var client := TagUpdate.new(self, steam)
	var ok := await client.run(ITEM, ["v5"], false)
	ok = ok and steam.calls.is_empty() and steam.tags == ["Co-op", "Strategy"] and steam.released == 1
	var applied := await client.run(ITEM, ["v5", "V5"], true)
	ok = ok and applied and steam.calls == ["start", "tags", "submit"]
	ok = ok and steam.tags == ["Co-op", "Strategy", "v5"] and steam.released == 3
	steam.calls.clear()
	var replay := await client.run(ITEM, ["V5"], true)
	ok = ok and replay and steam.calls.is_empty()
	steam.wrong_owner = true
	var wrong_owner := await client.run(ITEM, ["v5", "other"], true)
	steam.wrong_owner = false
	steam.incomplete_tags = true
	var incomplete := await client.run(ITEM, ["v5", "other"], true)
	ok = ok and not wrong_owner and not incomplete and steam.calls.is_empty() and steam.released == 6
	print("Workshop tags mock ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
