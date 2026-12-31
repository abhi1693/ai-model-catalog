"use client";
import { type ReactNode, useEffect, useRef } from "react";
import { PopupContainer } from "../atoms/popup-container";

type Props = {
  children: ReactNode;
  titleId: string;
  className?: string;
  onClose: () => void;
  scrollKey?: string;
};

export function Dialog({
  children,
  titleId,
  className,
  onClose,
  scrollKey,
}: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    const trigger = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (trigger instanceof HTMLElement)
        trigger.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => {
    ref.current?.scrollTo(0, 0);
  }, [scrollKey]);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className={className}
      onCancel={onClose}
      closedby="any"
    >
      <PopupContainer value={ref}>{children}</PopupContainer>
    </dialog>
  );
}
