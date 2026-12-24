"""Shared no-dependency Direct Transfer policy/protocol contract."""
FILE_LIMIT=64*1024*1024
FILE_TYPES={'.png','.jpg','.jpeg','.webp','.gif','.wav','.mp3','.flac','.ogg','.m4a','.mp4','.webm','.mov','.glb','.stl','.obj','.3mf','.ply','.splat','.zip'}
class DirectUnavailable(RuntimeError):pass
