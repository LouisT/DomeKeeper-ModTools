extends Game

# Build a native lobby and loadout with one keeper per requested slot for local and LAN runs
func startGameInMode(_mode: Const.ENTER_PLAY_MODE, _custom: bool, settings: DomeEditorConf):
	# Treat offline sessions as hosts so they can build their own loadout
	var local_game := settings.multiplayer_mode != Const.DEV_ENTER_MULTIPLAYER_MODE.NETWORK
	var host := local_game or "--server" in OS.get_cmdline_args()
	var expected := 2
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--dk-players="):
			expected = arg.trim_prefix("--dk-players=").to_int()
	# Wait for the connection handshake before the guest announces its local devices
	if not host:
		while Network.clients.is_empty() or Network.local_connection_state == Network.ConnectionState.HANDSHAKE:
			await get_tree().process_frame
	var local_count := expected
	if local_game:
		# Keep the split-screen option and offline network mode consistent for solo previews
		Options.enableSplitScreen = expected > 1
		Network.multiplayer_mode = Network.MultiplayerMode.OFFLINE_SINGLEPLAYER if expected == 1 else Network.MultiplayerMode.OFFLINE_SPLITSCREEN
	else:
		# Split devices between the peers and give the host the extra slot for odd counts
		local_count = ceili(expected / 2.0) if host else floori(expected / 2.0)
	for device in local_count:
		Lobby.simple_add(device)
	if not host:
		return
	# Wait until all devices have joined so the host builds the loadout from the complete roster
	while Lobby.members.size() < expected:
		await get_tree().process_frame
	var loadout = Loadout.default()
	var dome: LoadoutDome = loadout.domes.front()
	dome.teamId = "team1"
	dome.domeId = "dome1"
	dome.primaryGadgetId = "shield"
	loadout.modeConfig[CONST.MODE_CONFIG_MAP_ARCHETYPE] = CONST.MAP_MEDIUM
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--dk-map="):
			loadout.modeConfig[CONST.MODE_CONFIG_MAP_ARCHETYPE] = arg.trim_prefix("--dk-map=")
			# Hard gives the LAN test a fractional Auto length to check on the guest
			loadout.difficultyByTeamId["map"] = -1
			loadout.difficultyByTeamId["team1"] = -1
	var classes := PackedStringArray()
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--dk-keepers="):
			classes = arg.trim_prefix("--dk-keepers=").split(",")
	for member in Lobby.members:
		var keeper := Loadout.createDefaultKeeper()
		keeper.teamId = dome.teamId
		# Use the editor's local Keeper choices unless the launcher provided an explicit roster
		keeper.keeperId = settings.p2_keeper if member.device_id == 1 else settings.p1_keeper
		if not classes.is_empty():
			# Offset guest indices by the host device count because each peer numbers devices from zero
			var first := 0 if member.peer_id == 1 else local_count
			keeper.keeperId = classes[first + member.device_id]
		keeper.skinId = "skin0"
		keeper.tutorialsActive = false
		keeper.deviceId = member.device_id
		keeper.peerId = member.peer_id
		# Use the game's ID formats for the loadout and lobby entry
		keeper.playerId = Utils.decode_player_id(member.player_id)
		member.keeper_id = Utils.encode_tech_id(keeper.keeperId)
		loadout.keepers.append(keeper)
	Lobby.send_lobby_update()
	configure_loadout(loadout)
	var start := LevelStartData.new()
	start.loadout = loadout
	StageManager.startStage("stages/landing/landing", [start])


# Let a mod customize the completed loadout before landing
func configure_loadout(_loadout: Loadout) -> void:
	pass
