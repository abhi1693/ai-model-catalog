// Next imports these local SVG assets as static images.
declare module "@lobehub/icons-static-svg/icons/*.svg" {
  import type { StaticImageData } from "next/image";
  const icon: StaticImageData;
  export default icon;
}
