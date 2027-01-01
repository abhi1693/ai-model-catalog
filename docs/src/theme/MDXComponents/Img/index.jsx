import React, { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import Image from "@theme-original/MDXComponents/Img";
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
        <Image {...props} />
      </button>
      {open && <Preview src={props.src} alt={props.alt} onClose={close} />}
    </>
  );
}
