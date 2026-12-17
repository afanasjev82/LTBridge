// A window in the middle of the page that needs an answer. Based on the Dialog of shadcn/ui.
import { Dialog as Base } from "@base-ui/react/dialog";
import type { ReactNode } from "react";

export function Dialog(props: {
  open: boolean;
  onOpenChange(open: boolean): void;
  title: string;
  children: ReactNode;
}) {
  const { open, onOpenChange, title, children } = props;
  return (
    <Base.Root open={open} onOpenChange={onOpenChange}>
      <Base.Portal>
        <Base.Backdrop className="fixed inset-0 z-30 bg-black/50" />
        <Base.Popup className="dialog">
          <Base.Title className="text-lg font-semibold">{title}</Base.Title>
          {children}
        </Base.Popup>
      </Base.Portal>
    </Base.Root>
  );
}
