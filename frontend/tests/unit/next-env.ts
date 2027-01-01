// esbuild does not substitute the public constants from the Next.js build.
import config from "../../next.config";

Object.assign(process.env, config.env);
