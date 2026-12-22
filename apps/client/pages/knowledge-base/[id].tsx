import dynamic from "~lib/dynamic";
import { getKnowledgeBaseUrl } from "~lib/runtime-config";

import "@blocknote/core/fonts/inter.css";
import "@blocknote/mantine/style.css";

const Editor = dynamic<{ kbBaseUrl?: string }>(
  () => import("../../components/KnowledgeBaseEditor"),
  {
    ssr: false,
  }
);

export default function KnowledgeBaseArticle({
  kbBaseUrl = getKnowledgeBaseUrl(),
}: {
  kbBaseUrl?: string;
}) {
  return <Editor kbBaseUrl={kbBaseUrl} />;
}
