import type { ArtifactState } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "./ui/card";

const styles: Record<ArtifactState, string> = {
  draft: "bg-muted text-muted-foreground",
  reviewed: "bg-warning/15 text-warning",
  approved: "bg-success/15 text-success",
};

const labels: Record<ArtifactState, string> = { draft: "Draft", reviewed: "Reviewed", approved: "Approved" };

export function ArtifactStateBadge({ state }: { state: ArtifactState }) {
  return <Badge className={cn(styles[state])}>{labels[state]}</Badge>;
}
