"""Image editing instructions for faithful single-view reconstruction."""

PROMPT = """Prepare this exact source image for 3D geometry, Gaussian splat reconstruction and texture projection.
Keep the object's identity, shape, proportions, pose, original view and perspective, design, colors, materials and fine details.
Isolate the whole subject, center it, and leave generous padding on every side. Use transparency if supported or a clean
neutral background. Remove unrelated objects, floating debris, harsh shadows, glare, bloom and excessive reflections.
Use soft, neutral, even lighting and correct exposure without bleaching bright material or lifting intentional black colors.
Reduce noise, compression artifacts and blur. Improve clarity at high resolution without oversharpening, invented details,
added accessories, or stylization. Preserve thin structures, silhouettes, color boundaries, patterns and surface properties.
Keep overlapping surfaces distinguishable. Do not crop, occlude, reshape or change the viewing angle of any part.
Favor faithful geometry, clean textures and complete detail over artistic appearance."""
