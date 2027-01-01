// Next's supported browsers already have its ES2019–22 polyfills. Keep
// URL.canParse for the older supported browser versions that still need it.
if (typeof URL.canParse !== "function") {
  URL.canParse = (url, base) => {
    try {
      return Boolean(new URL(url, base));
    } catch {
      return false;
    }
  };
}
