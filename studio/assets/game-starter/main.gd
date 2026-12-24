extends Node3D
## Signal Garden: collect three beacons, then reach the exit. All geometry is editable.

@onready var player: CharacterBody3D = $Explorer
@onready var camera: Camera3D = $Camera
@onready var guide: Label = $Overlay/Guide

const SPEED := 4.6
const START := Vector3(0, 1.1, 0)
const TOKENS := [Vector3(2, 0.7, 0), Vector3(4, 0.7, 0), Vector3(6, 0.7, 0)]
const EXIT := Vector3(8, 0.05, 0)
var signals_found := 0
var won := false
var beacons: Array[MeshInstance3D] = []
var exit_pad: MeshInstance3D
var asset_loaded := false

func _ready() -> void:
	for pos: Vector3 in TOKENS:
		var beacon := mesh_at(SphereMesh.new(), pos, Color("f6c563"))
		beacon.scale = Vector3(0.48, 0.65, 0.48)
		beacons.push_back(beacon)
	exit_pad = mesh_at(BoxMesh.new(), EXIT, Color("8e687b"))
	exit_pad.scale = Vector3(1.3, 0.11, 1.3)
	for x in range(-8, 11, 2):
		for z in [-5, 5]:
			var column := mesh_at(BoxMesh.new(), Vector3(x, 0.8, z), Color("31414f"))
			column.scale = Vector3(0.63, 1.6, 0.63)
	_load_decoration()
	update_label()

func _load_decoration() -> void:
	if not FileAccess.file_exists("res://decorative.glb"):
		return
	var packed := load("res://decorative.glb") as PackedScene
	if packed == null:
		push_warning("Optional GLB could not be imported.")
		return
	var decoration := packed.instantiate() as Node3D
	if decoration == null:
		push_warning("Optional GLB does not contain a 3D node.")
		return
	add_child(decoration)
	decoration.position = Vector3(-4, 0, -3)
	asset_loaded = true

func mesh_at(geometry: PrimitiveMesh, pos: Vector3, color: Color) -> MeshInstance3D:
	var prop := MeshInstance3D.new()
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	geometry.material = material
	prop.mesh = geometry
	prop.position = pos
	add_child(prop)
	return prop

func update_label() -> void:
	if won:
		guide.text = "Signal restored! Press R to replay."
	elif signals_found == 3:
		guide.text = "All 3 beacons found. Enter the green exit pad."
	else:
		guide.text = "SIGNAL GARDEN    •    WASD to move    •    Beacons %d / 3" % signals_found

func restart() -> void:
	player.position = START
	player.velocity = Vector3.ZERO
	signals_found = 0
	won = false
	for beacon in beacons:
		beacon.show()
	exit_pad.mesh.material.albedo_color = Color("8e687b")
	update_label()

func _unhandled_key_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.physical_keycode == KEY_R:
		restart()

func _physics_process(delta: float) -> void:
	var stick := Input.get_vector("west", "east", "north", "south")
	player.velocity.x = stick.x * SPEED
	player.velocity.z = stick.y * SPEED
	if not player.is_on_floor():
		player.velocity.y -= 17.0 * delta
	player.move_and_slide()
	if player.position.y < -4.0:
		restart()
	for beacon in beacons:
		if beacon.visible and player.position.distance_to(beacon.position) < 0.8:
			beacon.hide()
			signals_found += 1
			if signals_found == 3:
				exit_pad.mesh.material.albedo_color = Color("74edbd")
			update_label()
	if not won and signals_found == 3 and Vector2(player.position.x, player.position.z).distance_to(Vector2(EXIT.x, EXIT.z)) < 0.7:
		won = true
		update_label()
	var target := player.position + Vector3(0, 6.6, 8.6)
	camera.position = camera.position.lerp(target, 1.0 - exp(-5.0 * delta))
	camera.look_at(player.position + Vector3(1.4, 0.28, -0.7))

