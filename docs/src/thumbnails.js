// Match the guide's 29.5rem preview at 1× and a high-density phone.
// The original remains available for zoom and larger pixel densities.
module.exports = function thumbnails(src, originalWidth) {
  return [472, 704]
    .filter((width) => width < originalWidth)
    .map((width) => ({ width, src: src + "." + width + ".webp" }));
};
