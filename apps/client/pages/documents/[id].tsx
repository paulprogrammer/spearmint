import dynamic from "~lib/dynamic";

const Editor = dynamic(() => import("../../components/NotebookEditor"), {
  ssr: false,
});

export default function Notebooks() {

  return (
    <>
      <Editor />
    </>
  );
}
