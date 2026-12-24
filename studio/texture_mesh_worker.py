"""Prepare geometry for UltraTex using the installed PixelArtistry runtime."""
import sys


def simplify(source, destination, target):
    import numpy as np
    import pymeshlab
    import trimesh

    mesh = trimesh.load_scene(source, process=False, allow_remote=False).to_geometry()
    if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
        raise ValueError('The source does not contain any triangle geometry.')
    models = pymeshlab.MeshSet()
    models.add_mesh(pymeshlab.Mesh(np.asarray(mesh.vertices, dtype=np.float64),
                                  np.asarray(mesh.faces, dtype=np.int32)))
    models.apply_filter('meshing_decimation_quadric_edge_collapse',
                        targetfacenum=target, preserveboundary=True)
    simplified = models.current_mesh()
    trimesh.Trimesh(vertices=simplified.vertex_matrix(), faces=simplified.face_matrix(),
                    process=False).export(destination)


if __name__ == '__main__':
    simplify(sys.argv[1], sys.argv[2], int(sys.argv[3]))
