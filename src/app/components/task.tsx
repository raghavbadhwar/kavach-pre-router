"use client";

// Adapted from Vercel AI Elements Task at ca8be60, Apache-2.0.
// Uses the narrow Radix package and a native trigger for keyboard interaction.
import * as Collapsible from "@radix-ui/react-collapsible";
import { ChevronDown, ListTree } from "lucide-react";
import type { ComponentProps } from "react";

export function Task({ children, defaultOpen = false, ...props }: ComponentProps<typeof Collapsible.Root>) {
  return <Collapsible.Root className="task" defaultOpen={defaultOpen} {...props}>{children}</Collapsible.Root>;
}

export function TaskTrigger({ children, ...props }: ComponentProps<typeof Collapsible.Trigger>) {
  return <Collapsible.Trigger className="task-trigger" {...props}>
    <ListTree size={15} aria-hidden="true" />
    <span>{children}</span>
    <ChevronDown size={15} className="task-chevron" aria-hidden="true" />
  </Collapsible.Trigger>;
}

export function TaskContent({ children, ...props }: ComponentProps<typeof Collapsible.Content>) {
  return <Collapsible.Content className="task-content" {...props}>{children}</Collapsible.Content>;
}
