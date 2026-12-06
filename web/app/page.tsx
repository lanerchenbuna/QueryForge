"use client";

import { CreateDomainModal } from "./studio/modals/create-domain-modal";
import { SettingsModal } from "./studio/modals/settings-modal";
import { UploadModal } from "./studio/modals/upload-modal";
import { downloadJson } from "./studio/shared-ui";
import { StudioSidebar, StudioTopbar } from "./studio/studio-shell";
import { useStudioWorkspace } from "./studio/use-studio-workspace";
import { AskView } from "./studio/views/ask-view";
import { DomainsView } from "./studio/views/domains-view";
import { OverviewView } from "./studio/views/overview-view";
import { RunsView } from "./studio/views/runs-view";
import { SemanticView } from "./studio/views/semantic-view";
import { SourcesView } from "./studio/views/sources-view";

export default function Home() {
  const ws = useStudioWorkspace();

  return (
    <div className="studio-shell">
      <a className="skip-link button-sm" href="#workspace-content">
        Skip to workspace
      </a>

      <StudioSidebar
        navigationRef={ws.navigationRef}
        mobileMenuOpen={ws.mobileMenuOpen}
        setMobileMenuOpen={ws.setMobileMenuOpen}
        activeView={ws.activeView}
        setActiveView={ws.setActiveView}
        activeDomain={ws.activeDomain}
        openSettings={() => ws.setSettingsOpen(true)}
      />

      <main className="main-frame">
        <StudioTopbar
          mobileMenuOpen={ws.mobileMenuOpen}
          setMobileMenuOpen={ws.setMobileMenuOpen}
          menuButtonRef={ws.menuButtonRef}
          activeView={ws.activeView}
          connection={ws.connection}
          activeDomain={ws.activeDomain}
          domains={ws.domains}
          domainMenuOpen={ws.domainMenuOpen}
          setDomainMenuOpen={ws.setDomainMenuOpen}
          domainButtonRef={ws.domainButtonRef}
          domainMenuRef={ws.domainMenuRef}
          selectDomain={ws.selectDomain}
          openCreateDomain={() => ws.setCreateDomainOpen(true)}
          openDomainsView={() => ws.setActiveView("domains")}
          theme={ws.theme}
          toggleTheme={ws.toggleTheme}
          openSettings={() => ws.setSettingsOpen(true)}
        />

        <div className="content-scroll" id="workspace-content" tabIndex={-1}>
          {ws.activeView === "domains" && (
            <DomainsView
              domains={ws.domains}
              activeDomainId={ws.activeDomain.id}
              sourceCounts={ws.uploadedSources.reduce<Record<string, number>>(
                (counts, source) => {
                  counts[source.domainId] = (counts[source.domainId] ?? 0) + 1;
                  return counts;
                },
                {},
              )}
              selectDomain={ws.selectDomain}
              createDomain={() => ws.setCreateDomainOpen(true)}
            />
          )}
          {ws.activeView === "overview" && (
            <OverviewView
              domain={ws.activeDomain}
              query={ws.query}
              setQuery={ws.setQuery}
              runQuery={ws.runQuery}
              openSources={() => ws.setActiveView("sources")}
              openSemantic={() => ws.setActiveView("semantic")}
              openAsk={() => ws.setActiveView("ask")}
              openRuns={() => ws.setActiveView("runs")}
              connection={ws.connection}
              runs={ws.activeDomainRuns}
            />
          )}
          {ws.activeView === "sources" && (
            <SourcesView
              domain={ws.activeDomain}
              uploadedSources={ws.activeDomainSources}
              openUpload={() => ws.setUploadOpen(true)}
              openSemantic={() => ws.setActiveView("semantic")}
            />
          )}
          {ws.activeView === "semantic" && (
            <SemanticView
              domain={ws.activeDomain}
              hasSources={
                ws.activeDomain.isSample || ws.activeDomainSources.length > 0
              }
              openUpload={() => ws.setUploadOpen(true)}
              tab={ws.semanticTab}
              setTab={ws.setSemanticTab}
              entityFilter={ws.entityFilter}
              setEntityFilter={ws.setEntityFilter}
              filteredEntities={ws.filteredEntities}
              selectedEntity={ws.selectedEntity}
              selectEntity={ws.setSelectedEntity}
              activeEntity={ws.activeEntity}
              toast={ws.setToast}
              openAsk={() => ws.setActiveView("ask")}
            />
          )}
          {ws.activeView === "ask" && (
            <AskView
              domain={ws.activeDomain}
              hasSources={
                ws.activeDomain.isSample || ws.activeDomainSources.length > 0
              }
              query={ws.query}
              setQuery={ws.setQuery}
              submitQuery={ws.submitQuery}
              runQuery={ws.runQuery}
              isRunning={ws.isRunning}
              runStage={ws.runStage}
              streaming={ws.connection === "live" && ws.useStreaming}
              useStreaming={ws.useStreaming}
              setUseStreaming={ws.setUseStreaming}
              streamState={ws.streamState}
              cancelStreamRun={ws.cancelStreamRun}
              result={ws.displayedResult}
              copySql={ws.copySql}
              downloadResult={ws.downloadResult}
              runs={ws.activeDomainRuns.slice(0, 4)}
              selectRun={ws.selectRun}
              connection={ws.connection}
            />
          )}
          {ws.activeView === "runs" && (
            <RunsView
              runs={ws.filteredRuns}
              allRuns={ws.activeDomainRuns}
              filter={ws.runFilter}
              setFilter={ws.setRunFilter}
              selectRun={ws.selectRun}
              downloadResult={() =>
                downloadJson(
                  ws.activeDomainRuns,
                  `${ws.activeDomain.slug}-run-history.json`,
                )
              }
            />
          )}
        </div>
      </main>

      {ws.uploadOpen && (
        <UploadModal
          domain={ws.activeDomain}
          step={ws.uploadStep}
          files={ws.uploadFiles}
          isProfiling={ws.isProfiling}
          sourceProfile={ws.sourceProfile}
          reviewed={ws.semanticReviewed}
          validated={ws.semanticValidated}
          semanticDraft={ws.semanticDraft}
          setSemanticDraft={ws.setSemanticDraft}
          resetValidation={() => ws.setSemanticValidated(false)}
          fileInputRef={ws.fileInputRef}
          close={() => {
            ws.setUploadOpen(false);
            ws.setUploadStep(1);
          }}
          handleFiles={ws.handleFiles}
          profileFiles={ws.profileFiles}
          setStep={ws.setUploadStep}
          setReviewed={ws.setSemanticReviewed}
          validateSemantic={ws.validateUploadSemantic}
          publishUpload={ws.publishUpload}
        />
      )}

      {ws.createDomainOpen && (
        <CreateDomainModal
          close={() => ws.setCreateDomainOpen(false)}
          createDomain={ws.createDomain}
        />
      )}

      {ws.settingsOpen && (
        <SettingsModal
          connection={ws.connection}
          close={() => ws.setSettingsOpen(false)}
        />
      )}

      {ws.toast && (
        <div className="toast" role="status">
          {ws.toast}
        </div>
      )}
    </div>
  );
}
