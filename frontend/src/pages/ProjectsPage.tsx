import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Pencil, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { Project } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, EmptyState, ErrorNote } from "@/components/ui/card";
import { FieldError, Input, Label } from "@/components/ui/input";

const projectsKey = ["projects"];

/** Every project, with ways to add, rename and delete one (AD-98). */
export function ProjectsPage() {
  const projects = useQuery({ queryKey: projectsKey, queryFn: api.projects.list });

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <h1 className="text-2xl font-semibold">Projects</h1>
      <NewProjectForm />
      <ErrorNote error={projects.error} />
      {projects.data?.length === 0 && <EmptyState title="No projects yet">Create one above to get started.</EmptyState>}
      <ul className="space-y-2">
        {projects.data?.map((p) => <ProjectRow key={p.id} project={p} />)}
      </ul>
    </div>
  );
}

function NewProjectForm() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => api.projects.create({ name: name.trim() }),
    onSuccess: (p) => {
      client.invalidateQueries({ queryKey: projectsKey });
      setName("");
      navigate(`/projects/${p.id}`);
    },
  });
  const problem = create.error instanceof ApiError ? create.error.fieldMessage("name") : undefined;
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) create.mutate();
  };
  return (
    <form onSubmit={onSubmit} className="space-y-1">
      <Label htmlFor="new-project">New project</Label>
      <div className="flex gap-2">
        <Input
          id="new-project"
          placeholder="Project name"
          value={name}
          maxLength={120}
          aria-invalid={!!problem}
          aria-describedby={problem ? "new-project-error" : undefined}
          onChange={(e) => setName(e.target.value)}
        />
        <Button type="submit" disabled={!name.trim() || create.isPending}>
          Create
        </Button>
      </div>
      <FieldError id="new-project-error" message={problem} />
      {create.error && !problem && <ErrorNote error={create.error} />}
    </form>
  );
}

function ProjectRow({ project }: { project: Project }) {
  const client = useQueryClient();
  const [mode, setMode] = useState<"view" | "rename" | "delete">("view");
  const [name, setName] = useState(project.name);
  const done = () => client.invalidateQueries({ queryKey: projectsKey });

  const rename = useMutation({
    mutationFn: () => api.projects.update(project.id, { name: name.trim() }),
    onSuccess: () => {
      setMode("view");
      done();
      client.invalidateQueries({ queryKey: ["project", project.id] });
    },
  });
  const remove = useMutation({ mutationFn: () => api.projects.remove(project.id), onSuccess: done });

  if (mode === "rename") {
    return (
      <li>
        <Card>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) rename.mutate();
            }}
          >
            <Input aria-label={`New name for ${project.name}`} value={name} maxLength={120} autoFocus onChange={(e) => setName(e.target.value)} />
            <Button type="submit" disabled={!name.trim() || rename.isPending}>
              Save
            </Button>
            <Button variant="ghost" onClick={() => { setName(project.name); setMode("view"); }}>
              Cancel
            </Button>
          </form>
          <ErrorNote error={rename.error} />
        </Card>
      </li>
    );
  }

  return (
    <li>
      <Card className="flex items-center gap-2 p-0 pr-2">
        <Link to={`/projects/${project.id}`} className="min-w-0 flex-1 p-4 hover:bg-muted">
          <span className="block truncate font-medium">{project.name}</span>
          {project.description && <span className="block truncate text-sm text-muted-foreground">{project.description}</span>}
        </Link>
        {mode === "delete" ? (
          <div className="flex items-center gap-2 text-sm" role="group" aria-label={`Delete ${project.name}?`}>
            <span>Delete it and everything in it?</span>
            <Button variant="destructive" size="sm" onClick={() => remove.mutate()} disabled={remove.isPending}>
              Delete
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setMode("view")}>
              Keep
            </Button>
          </div>
        ) : (
          <>
            <Button variant="ghost" size="icon" aria-label={`Rename ${project.name}`} onClick={() => setMode("rename")}>
              <Pencil className="size-4" />
            </Button>
            <Button variant="ghost" size="icon" aria-label={`Delete ${project.name}`} onClick={() => setMode("delete")}>
              <Trash2 className="size-4" />
            </Button>
          </>
        )}
      </Card>
      <ErrorNote error={remove.error} />
    </li>
  );
}
