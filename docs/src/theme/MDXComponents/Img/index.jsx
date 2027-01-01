import React, { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import Image from "@theme-original/MDXComponents/Img";
import thumbnails from "../../../thumbnails";
import { useDialogOption } from "../../../useOption";
import styles from "./styles.module.css";

function Preview({ src, alt, onClose }) {
  const dialog = useRef(null);
  useEffect(() => {
    const node = dialog.current;
    node.closedBy = "any";
    node.showModal();
    return () => node.close();
  }, []);

  return createPortal(
    <dialog
      ref={dialog}
      aria-label="Enlarged screenshot"
      className={styles.preview}
      onClose={onClose}
    >
      <form method="dialog">
        <button type="submit" className={styles.close} aria-label="Close" />
        <button type="submit" className={styles.zoomOut} aria-label="Zoom out">
          <img src={src} alt={alt} />
        </button>
      </form>
    </dialog>,
    document.body,
  );
}

function previewSources({ src, width }) {
  // Docusaurus emits the hashed images at build time. The development
  // server and external images still use their original URLs.
  if (
    process.env.NODE_ENV !== "production" ||
    !/^\/.*assets\/images\/[^/]+\.png$/.test(src)
  )
    return;
  const previews = thumbnails(src, width);
  if (!previews.length) return;
  return {
    sizes: "(max-width: 31.5rem) calc(100vw - 2rem), 29.5rem",
    srcSet: [...previews, { src, width }]
      .map((image) => image.src + " " + image.width + "w")
      .join(", "),
  };
}

export default function Screenshot(props) {
  const { open, trigger, show, close } = useDialogOption("image", props.alt);
  if (!props.alt) return <Image {...props} />;
  return (
    <>
      <button
        type="button"
        aria-label={"Enlarge " + props.alt}
        aria-haspopup="dialog"
        className={styles.thumbnail}
        ref={trigger}
        onClick={show}
      >
        <Image {...props} {...previewSources(props)} />
      </button>
      {open && <Preview src={props.src} alt={props.alt} onClose={close} />}
    </>
  );
}
