"use client";

import { useId, useState } from "react";
import { useLang } from "@/lib/i18n";
import { Icon, type IconName } from "./icons";
import { inputClass, Sheet } from "./ui";

export type Command = { label: string; icon: IconName; run: () => void };

export function CommandPalette({
  open,
  onClose,
  commands,
}: {
  open: boolean;
  onClose: () => void;
  commands: Command[];
}) {
  const { t } = useLang();
  return (
    <Sheet open={open} onClose={onClose} title={t.commands}>
      <Palette commands={commands} onClose={onClose} />
    </Sheet>
  );
}

function Palette({ commands, onClose }: { commands: Command[]; onClose: () => void }) {
  const { t } = useLang();
  const [text, setText] = useState("");
  const [index, setIndex] = useState(0);
  const listId = useId();
  const found = commands.filter((c) => c.label.toLowerCase().includes(text.trim().toLowerCase()));
  const at = Math.min(index, found.length - 1);

  const run = (command: Command | undefined) => {
    if (!command) return;
    onClose();
    command.run();
  };

  return (
    <div className="flex flex-col gap-2 pt-1">
      <input
        autoFocus
        role="combobox"
        aria-expanded="true"
        aria-controls={listId}
        aria-activedescendant={at >= 0 ? `${listId}-${at}` : undefined}
        aria-label={t.commandsHint}
        placeholder={t.commandsHint}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setIndex(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") setIndex(Math.min(at + 1, found.length - 1));
          else if (e.key === "ArrowUp") setIndex(Math.max(at - 1, 0));
          else if (e.key === "Enter") run(found[at]);
          else return;
          e.preventDefault();
        }}
        className={inputClass}
      />
      <ul id={listId} role="listbox" aria-label={t.commands}>
        {found.map((command, i) => (
          <li
            key={command.label}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === at}
            onClick={() => run(command)}
            className={`flex min-h-12 cursor-pointer items-center gap-3 rounded-sm px-3 font-semibold ${i === at ? "bg-leaf-soft" : ""}`}
          >
            <Icon name={command.icon} size={20} />
            {command.label}
          </li>
        ))}
      </ul>
    </div>
  );
}
