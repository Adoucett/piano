import { useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { HandModeToggle } from "./HandModeToggle";
import { SingleScale } from "./SingleScale";
import { CompSolo } from "./CompSolo";
import { LiveSoloHelper } from "./LiveSoloHelper";

/** Practice mode container. Three sub-tabs (Single scale / Chord changes /
 *  Live solo helper) and a top-of-page hand-mode toggle. */
export function PracticeMode() {
  const [tab, setTab] = useState("single");
  const [pipedChanges, setPipedChanges] = useState<string | undefined>(undefined);

  const handlePipe = (text: string) => {
    setPipedChanges(text);
    setTab("changes");
  };

  return (
    <div className="flex h-full w-full flex-col overflow-hidden p-3">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Practice</h2>
        <HandModeToggle />
      </div>
      <Tabs value={tab} onValueChange={setTab} className="flex min-h-0 flex-1 flex-col">
        <TabsList className="self-start">
          <TabsTrigger value="single">Single scale</TabsTrigger>
          <TabsTrigger value="changes">Chord changes</TabsTrigger>
          <TabsTrigger value="solo">Live solo helper</TabsTrigger>
        </TabsList>
        <TabsContent value="single" className="min-h-0 flex-1 overflow-auto scrollbar-thin">
          <SingleScale />
        </TabsContent>
        <TabsContent value="changes" className="min-h-0 flex-1 overflow-auto scrollbar-thin">
          <CompSolo initialText={pipedChanges} />
        </TabsContent>
        <TabsContent value="solo" className="min-h-0 flex-1 overflow-auto scrollbar-thin">
          <LiveSoloHelper onPipeProgression={handlePipe} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
