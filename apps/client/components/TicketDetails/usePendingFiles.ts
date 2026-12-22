import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "@/shadcn/hooks/use-toast";
import { checkAttachments } from "./utils";

export interface PendingPreview {
  file: File;
  name: string;
  type: string;
  url: string;
}

/** Files queued for upload plus their object-URL previews (revoked on change/unmount). */
export function usePendingFiles() {
  const [files, setFiles] = useState<File[]>([]);

  const previews = useMemo<PendingPreview[]>(
    () =>
      files.map((file) => ({
        file,
        name: file.name,
        type: file.type || "application/octet-stream",
        url: URL.createObjectURL(file),
      })),
    [files]
  );

  useEffect(
    () => () => previews.forEach((p) => URL.revokeObjectURL(p.url)),
    [previews]
  );

  /** Queue files, toasting any that exceed the size limit. */
  const add = useCallback((incoming: File[]) => {
    const { accepted, rejected } = checkAttachments(incoming);
    rejected.forEach(({ reason }) =>
      toast({ variant: "destructive", title: "File too large", description: reason })
    );
    if (accepted.length) setFiles((prev) => [...prev, ...accepted]);
  }, []);

  const remove = useCallback(
    (file: File) => setFiles((prev) => prev.filter((f) => f !== file)),
    []
  );

  const clear = useCallback(() => setFiles([]), []);

  return { files, previews, add, remove, replace: setFiles, clear };
}
