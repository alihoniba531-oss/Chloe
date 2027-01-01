"use client";

import { useEffect, useRef, useState, type JSX, type KeyboardEvent } from "react";
import { ImagePlus } from "lucide-react";
import { cn } from "@/lib/utils";

export type ImageMenuItem = {
  key: "see" | "generate" | "edit";
  label: string;
  description: string;
  disabled: boolean;
  title?: string;
  onSelect: () => void;
};

type MenuPlacement = {
  flipDown: boolean;
  alignRight: boolean;
};

function computeMenuPlacement(
  trigger: HTMLButtonElement | null,
  menu: HTMLDivElement | null,
  itemCount: number,
): MenuPlacement | null {
  if (typeof window === "undefined" || !trigger || typeof trigger.getBoundingClientRect !== "function") {
    return null;
  }
  const rect = trigger.getBoundingClientRect();
  const menuRect = menu?.getBoundingClientRect();
  const menuWidth = menuRect?.width || Math.min(280, window.innerWidth - 32);
  const menuHeight = menuRect?.height || itemCount * 64 + 24;
  const margin = 12;
  return {
    flipDown: rect.top < menuHeight + margin && window.innerHeight - rect.bottom > rect.top,
    alignRight: rect.left + menuWidth > window.innerWidth - margin && rect.right >= menuWidth,
  };
}

export default function ComposerImageMenu({
  items,
  disabled = false,
  active = false,
}: {
  items: ImageMenuItem[];
  disabled?: boolean;
  active?: boolean;
}): JSX.Element {
  const [open, setOpen] = useState(false);
  const [placement, setPlacement] = useState<MenuPlacement>({ flipDown: false, alignRight: false });
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const allDisabled = items.every((item) => item.disabled);
  const triggerDisabled = disabled || allDisabled;
  const isOpen = open && !triggerDisabled;
  const firstEnabledIndex = items.findIndex((item) => !item.disabled);

  useEffect(() => {
    if (!triggerDisabled) return;
    // R2-4: drop the open state while disabled so re-enabling does not reopen the menu.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setOpen(false);
  }, [triggerDisabled]);

  useEffect(() => {
    if (!isOpen) return;
    itemRefs.current[firstEnabledIndex]?.focus();
  }, [isOpen, firstEnabledIndex]);

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleResize = () => {
      const next = computeMenuPlacement(triggerRef.current, menuRef.current, items.length);
      if (next) setPlacement(next);
    };
    document.addEventListener("pointerdown", handlePointerDown);
    window.addEventListener("resize", handleResize);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      window.removeEventListener("resize", handleResize);
    };
  }, [isOpen, items.length]);

  const focusEnabledItem = (step: 1 | -1) => {
    const enabledItems = itemRefs.current.filter((item): item is HTMLButtonElement => !!item && !item.disabled);
    if (!enabledItems.length) return;
    const currentIndex = enabledItems.indexOf(document.activeElement as HTMLButtonElement);
    const nextIndex = currentIndex < 0
      ? (step === 1 ? 0 : enabledItems.length - 1)
      : (currentIndex + step + enabledItems.length) % enabledItems.length;
    enabledItems[nextIndex]?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!isOpen) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      triggerRef.current?.focus();
      return;
    }
    if (event.key === "Tab") {
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      focusEnabledItem(event.key === "ArrowDown" ? 1 : -1);
    }
  };

  const handleSelect = (item: ImageMenuItem) => {
    setOpen(false);
    item.onSelect();
    triggerRef.current?.focus();
  };

  return (
    <div ref={rootRef} className="relative" onKeyDown={handleKeyDown}>
      <button
        ref={triggerRef}
        type="button"
        disabled={triggerDisabled}
        aria-haspopup="menu"
        aria-expanded={isOpen}
        aria-label="图片：发图给 Chloe 看、生成图片或改一张图"
        className={cn("btn btn-quiet h-8 px-2 text-fs-12 max-md:h-10", active && "text-[color:var(--ink)]")}
        onClick={() => {
          if (!isOpen) {
            const next = computeMenuPlacement(triggerRef.current, menuRef.current, items.length);
            if (next) setPlacement(next);
          }
          setOpen((previous) => !previous);
        }}
      >
        <ImagePlus size={14} aria-hidden="true" />
        <span>图片</span>
      </button>
      {isOpen && (
        <div
          ref={menuRef}
          role="menu"
          aria-label="图片操作"
          className={cn(
            "ceramic-card absolute bottom-full left-0 z-[60] mb-2",
            "w-[min(280px,calc(100vw-32px))] max-h-[min(60dvh,320px)] overflow-y-auto overscroll-contain p-1.5",
            placement?.flipDown && "bottom-auto top-full mb-0 mt-2",
            placement?.alignRight && "left-auto right-0",
          )}
          style={{ backdropFilter: "var(--bd)", WebkitBackdropFilter: "var(--bd)" }}
        >
          {items.map((item, index) => (
            <button
              key={item.key}
              ref={(node) => {
                itemRefs.current[index] = node;
              }}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              title={item.title}
              className="min-h-11 w-full rounded-[8px] px-3 py-2 text-left hover:bg-[color:var(--fill)] disabled:opacity-45 disabled:cursor-not-allowed"
              onClick={() => handleSelect(item)}
            >
              <span className="block text-fs-15 text-[color:var(--ink)]">{item.label}</span>
              <span className="block text-fs-12 text-[color:var(--ink2)]">{item.description}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
