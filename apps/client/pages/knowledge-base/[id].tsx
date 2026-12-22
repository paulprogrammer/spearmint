import dynamic from "~lib/dynamic";
import { getKnowledgeBaseUrl } from "~lib/runtime-config";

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
