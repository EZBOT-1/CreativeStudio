extends SceneTree

func _initialize() -> void:
	_run.call_deferred()

func fail_test(reason: String) -> void:
	printerr("STARTER_SMOKE_FAIL: " + reason)
	quit(1)

func _run() -> void:
	var resource := load("res://main.tscn") as PackedScene
	if resource == null:
		fail_test("main scene did not load")
		return
	var scene = resource.instantiate()
	root.add_child(scene)
	for frame in range(60):
		await physics_frame
	if not scene.player.is_on_floor() or scene.player.position.y < 0.5:
		fail_test("player did not settle on the collision floor")
		return
	if FileAccess.file_exists("res://decorative.glb") and not scene.asset_loaded:
		fail_test("optional GLB did not import as an instantiated scene")
		return
	Input.action_press("east")
	for frame in range(160):
		await physics_frame
		if scene.won:
			break
	Input.action_release("east")
	if scene.player.position.x < 7.0 or scene.signals_found != 3 or not scene.won:
		fail_test("input, beacon collection, or exit condition failed")
		return
	scene.restart()
	if scene.won or scene.signals_found or scene.player.position.x != 0.0:
		fail_test("replay did not reset")
		return
	print("STARTER_SMOKE_OK")
	quit()

