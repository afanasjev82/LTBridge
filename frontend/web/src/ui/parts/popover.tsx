// A small window at a button. Based on the Popover of shadcn/ui.
import { Popover as Base } from "@base-ui/react/popover";
import type { ReactElement, ReactNode } from "react";

export function Popover(props: {
  /** The button that opens the window. Without it the window needs an `anchor` and `open`. */
  trigger?: ReactElement;
  anchor?: { getBoundingClientRect(): DOMRect } | null;
  label: string;
  children: ReactNode;
  open?: boolean;
  onOpenChange?(open: boolean): void;
}) {
  const { trigger, anchor, label, children, open, onOpenChange } = props;
  return (
    <Base.Root open={open} onOpenChange={onOpenChange}>
      {trigger && <Base.Trigger render={trigger} />}
      <Base.Portal>
        <Base.Positioner
          anchor={anchor}
          className="z-20"
          align="start"
          sideOffset={6}
          collisionPadding={12}
        >
          <Base.Popup className="pop" aria-label={label}>
            {children}
          </Base.Popup>
        </Base.Positioner>
      </Base.Portal>
    </Base.Root>
  );
}
