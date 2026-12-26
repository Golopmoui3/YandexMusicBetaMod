import { Editor } from "@monaco-editor/react";
import { useTheme } from "@ui/contexts/ThemeContext";

export function CodeEditor(props: any) {
  const { resolvedTheme } = useTheme();

  return (
    <Editor
      height={props.height || "400px"}
      theme={resolvedTheme === "dark" ? "vs-dark" : "vs"}
      defaultLanguage="json"
      defaultValue="{}"
      options={{
        wordWrap: "on",
        stickyScroll: {
          enabled: false,
        },
        minimap: {
          enabled: false,
        },
        scrollbar: {
          useShadows: false,
        },
      }}
      className="border-border overflow-hidden rounded-sm"
      {...props}
    />
  );
}

export default CodeEditor;
