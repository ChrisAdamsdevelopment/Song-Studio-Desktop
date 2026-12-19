"""Shared local/HTTPS tool surface; one implementation of the song workflows.
All consequential hosted calls pass the supplied verified-identity guard."""
from functools import wraps
from song_studio import VERSION
from song_studio_workflow import workflow_contract
from mcp.types import ToolAnnotations
from pydantic import BaseModel
from typing import Any

class BreakdownResult(BaseModel):
    result:dict[str,Any]

WRITE={"start_song","record_song_stage","submit_song_candidate","record_song_review","record_creator_selection","record_song_feedback","prepare_suno_handoff","submit_instrumental_breakdown","submit_vocal_direction","refresh_song_methods"}

def register_song_tools(server,studio,pins_loader,*,authorize=None,local=True,scope="song:studio"):
    def tool(fn):
        name=fn.__name__
        @wraps(fn)
        def checked(*args,**kwargs):
            if authorize is not None:authorize()
            return fn(*args,**kwargs)
        options={"annotations":ToolAnnotations(readOnlyHint=name not in WRITE,destructiveHint=False,openWorldHint=False)}
        if authorize is not None:options["meta"]={"securitySchemes":[{"type":"oauth2","scopes":[scope]}]}
        server.tool(**options)(checked)
        return checked
    @tool
    def studio_status()->dict:
        """Check the actual runtime and current method revisions."""
        pins=pins_loader()
        return {"version":VERSION,"local":local,"knowledge":[{"id":p["id"],"revision":p["revision"]} for p in pins],"provider_calls":False,"generation":"manual Suno paste; no automatic submission"}
    @tool
    def get_song_workflow()->dict:
        """Get current schemas, applicable stages, modes and review topics."""
        return workflow_contract()
    @tool
    def build_instrumental_breakdown(duration:int=30,profile:str="deathcore",bpm:int=160)->BreakdownResult:
        """Build and validate a short instrumental metal breakdown package. No song mutation, audio generation or provider call. Duration is a musical plan, not audio verification."""
        from song_studio_breakdown import build_breakdown,verify_breakdown
        result=build_breakdown(duration,profile,bpm)
        if not verify_breakdown(result):raise RuntimeError("Breakdown package validation failed")
        return BreakdownResult(result=result)
    @tool
    def submit_instrumental_breakdown(run_id:str,title:str,duration:int=30,profile:str="deathcore",bpm:int=160,model:str="v6.1")->BreakdownResult:
        """Compile and persist an exact breakdown candidate in a planned instrumental-mode run. Review and explicit selection are still required. No provider dispatch."""
        return BreakdownResult(result=studio.submit_breakdown(run_id,title,duration,profile,bpm,model))
    @tool
    def build_vocal_direction(title:str,lyrics:str,cast_type:str="male_female_duet",voices:list[dict[str,Any]]|None=None,section_assignments:list[dict[str,Any]]|None=None,existing_style:str="",exclude:str="",model:str="v6.1",single_singer_multi_mode:bool=False,preset_id:str|None=None,musical_style:dict[str,str]|None=None,preserve_existing_style:bool=True)->BreakdownResult:
        """Compile and validate a solo, duet, or creative-preset vocal performance package while preserving every performed lyric word, mid-section production cue, and existing musical settings. No song mutation, audio generation, or provider call."""
        from song_studio_vocal_director import compile_vocal_direction,verify_vocal_package
        if preset_id is not None:
            from song_studio_regional_presets import compile_creative_preset
            result=compile_creative_preset(preset_id,title=title,lyrics=lyrics,voices=voices,musical_style=musical_style,preserve_existing_style=preserve_existing_style,existing_style=existing_style,exclude=exclude,section_assignments=section_assignments,model=model,single_singer_multi_mode=single_singer_multi_mode)
        else:
            result=compile_vocal_direction(title=title,lyrics=lyrics,cast_type=cast_type,voices=voices,section_assignments=section_assignments,musical_style=musical_style,existing_style=existing_style,exclude=exclude,model=model,single_singer_multi_mode=single_singer_multi_mode)
        if not verify_vocal_package(result,source_lyrics=lyrics):raise RuntimeError("Vocal direction package validation failed")
        return BreakdownResult(result=result)
    @tool
    def submit_vocal_direction(run_id:str,title:str,lyrics:str,cast_type:str="male_female_duet",voices:list[dict[str,Any]]|None=None,section_assignments:list[dict[str,Any]]|None=None,existing_style:str="",exclude:str="",model:str="v6.1",single_singer_multi_mode:bool=False,parent_candidate_id:str|None=None,revision_note:str="",branch:str|None=None,preset_id:str|None=None,musical_style:dict[str,str]|None=None,preserve_existing_style:bool=True,applied_techniques:list[str]|None=None,technique_overrides:list[str]|None=None,reference_receipt:dict[str,Any]|None=None,reference_skip_reason:str|None=None)->BreakdownResult:
        """Compile and persist a verified vocal-direction or creative-preset candidate in a planned compose-mode run while preserving performed lyrics, non-vocal production cues, and existing musical style. Optional applied_techniques, technique_overrides, reference_receipt, and reference_skip_reason record verifiable method-enforcement declarations. Review and explicit creator selection are still required. No provider dispatch."""
        from song_studio_vocal_director import compile_vocal_direction,verify_vocal_package
        if preset_id is not None:
            from song_studio_regional_presets import compile_creative_preset
            compiled=compile_creative_preset(preset_id,title=title,lyrics=lyrics,voices=voices,musical_style=musical_style,preserve_existing_style=preserve_existing_style,existing_style=existing_style,exclude=exclude,section_assignments=section_assignments,model=model,single_singer_multi_mode=single_singer_multi_mode)
        else:
            compiled=compile_vocal_direction(title=title,lyrics=lyrics,cast_type=cast_type,voices=voices,section_assignments=section_assignments,musical_style=musical_style,existing_style=existing_style,exclude=exclude,model=model,single_singer_multi_mode=single_singer_multi_mode)
        if not verify_vocal_package(compiled,source_lyrics=lyrics):raise RuntimeError("Vocal direction package validation failed")
        fields=compiled["fields"]
        return BreakdownResult(result=studio.submit(run_id,fields["title"],fields["lyrics"],compiled["style_parts"],fields["exclude"],parent_candidate_id=parent_candidate_id,revision_note=revision_note,branch=branch,model=model,vocal_direction=compiled,applied_techniques=applied_techniques,technique_overrides=technique_overrides,reference_receipt=reference_receipt,reference_skip_reason=reference_skip_reason))
    @tool
    def start_song(brief:str,mode:str="compose",source:str="",protected:list[str]|None=None,ratio:float|None=None,tolerance:float=.03,forbidden:list[str]|None=None,editable_lines:list[int]|None=None,compression_metric:str="words",revision_mode:str|None=None)->dict:
        """Create song intent and automatically retrieve applicable music methods. Use returned background_methods internally, never ask creator to choose research."""
        return studio.start(brief,mode,source,protected,ratio,tolerance,forbidden,editable_lines,compression_metric,revision_mode)
    @tool
    def record_song_stage(run_id:str,stage:str,payload:dict,actor:str="conversation-assistant",model:str="unknown")->dict:
        """Record a creative artifact; plan returns server-pinned pre-draft music methods. Apply internally before submitting. Changes invalidate downstream artifacts."""
        return studio.record_stage(run_id,stage,payload,actor,model)
    @tool
    def submit_song_candidate(run_id:str,title:str,lyrics:str,genre:str,pulse:str,players:str,performance:str,arc:str,mix:str,exclude:str="",parent_candidate_id:str|None=None,revision_note:str="",branch:str|None=None,model:str="unknown",applied_techniques:list[str]|None=None,technique_overrides:list[str]|None=None,reference_receipt:dict[str,Any]|None=None,reference_skip_reason:str|None=None)->dict:
        """Submit complete candidate after plan retrieval; use relevant returned methods. Optional applied_techniques, technique_overrides, reference_receipt, and reference_skip_reason record verifiable method-enforcement declarations. Cross-field review must anchor a Knowledge <retrieved ID>: explanation or Knowledge override: reason."""
        return studio.submit(run_id,title,lyrics,dict(genre=genre,pulse=pulse,players=players,performance=performance,arc=arc,mix=mix),exclude,parent_candidate_id=parent_candidate_id,revision_note=revision_note,branch=branch,model=model,applied_techniques=applied_techniques,technique_overrides=technique_overrides,reference_receipt=reference_receipt,reference_skip_reason=reference_skip_reason)
    @tool
    def evaluate_song_candidate(run_id:str,candidate_id:str)->dict:
        """Evaluate an existing candidate against founder method contracts, retrieved-vs-applied technique corroboration, recorded reviews, and listening evidence without mutating the song."""
        return studio.evaluate_candidate(run_id,candidate_id)
    @tool
    def assist_song_lyrics(lyrics:str="",target_word:str="",line:str="",genre:str|None=None,region:str|None=None,language:str|None=None,mature_context:bool=False,harsh_female_ee_check:bool=False)->dict:
        """Non-destructive pronunciation, contextual rhyme, musical-lexicon vocabulary, regional language authenticity, and genre-conditioned vocal-phrasing analysis. Never rewrites or mutates user lyrics."""
        from song_studio_lyric_tools import analyze_line,assist_lyric_passage
        if not isinstance(lyrics,str) or not isinstance(line,str) or (not lyrics.strip() and not line.strip()):
            raise ValueError("Provide lyrics or a single line to analyze.")
        out:dict[str,Any]={"lyrics_preserved_unchanged":True}
        if lyrics.strip():
            out["passage"]=assist_lyric_passage(lyrics,target_word=target_word,genre=genre,region=region,language=language,mature_context=mature_context,harsh_female_ee_check=harsh_female_ee_check)
        if line.strip():
            out["line"]=analyze_line(line,genre=genre,region=region,language=language,mature_context=mature_context,avoid_high_front_ee=harsh_female_ee_check)
        return out
    @tool
    def extract_structural_reference_profile(reference_lyrics:str="",synced_lrc:str="",target_genre:str|None=None,description:str="",skip_reason:str|None=None)->dict:
        """Compute a non-reconstructive structural, prosodic, phonological, and vocal-affordance profile plus a verifiable reference_receipt (or justified-skip receipt) for reference-informed songwriting. Stores and returns zero raw lyrics."""
        from song_studio_lyric_reference import build_reference_receipt
        from song_studio_reference_features import extract_structural_reference_profile as _extract_profile
        if isinstance(reference_lyrics,str) and reference_lyrics.strip():
            if len(reference_lyrics)>50000 or (isinstance(synced_lrc,str) and len(synced_lrc)>80000):
                raise ValueError("Reference text exceeds analysis size bound.")
            prof=_extract_profile(reference_lyrics,synced_lrc if isinstance(synced_lrc,str) else "")
            receipt=build_reference_receipt(prof,target_genre=target_genre,description=description or "")
            return {"status":"analyzed_non_reconstructive","raw_lyrics_stored":False,"structural_profile":prof,"reference_receipt":receipt}
        receipt=build_reference_receipt(None,skip_reason=skip_reason,target_genre=target_genre,description=description or "")
        return {"status":receipt["status"],"raw_lyrics_stored":False,"structural_profile":None,"reference_receipt":receipt}
    @tool
    def get_song_critique_context(run_id:str,candidate_id:str,dimension:str)->dict:
        """Retrieve bounded exact candidate context for one review dimension."""
        return studio.critique_context(run_id,candidate_id,dimension)
    @tool
    def record_song_review(run_id:str,candidate_id:str,package_sha256:str,dimension:str,findings:list[dict],recommendation:str,reviewer:str="conversation-assistant",model:str="unknown",independent:bool=False)->dict:
        """Record anchored critique. For cross_field, use a finding action beginning Knowledge <retrieved ID>: rationale, or Knowledge override: reason; quote exact candidate text. Revise blocks draft."""
        return studio.record_review(run_id,candidate_id,package_sha256,dimension,findings,recommendation,reviewer,model,independent)
    @tool
    def compare_song_candidates(run_id:str)->dict:
        """Compare actual alternatives, constraints and attributed reviews."""
        return studio.compare(run_id)
    @tool
    def get_song_package(run_id:str,candidate_id:str)->dict:
        """Retrieve copy-ready lyrics, style and exclusions only after checks and required reviews."""
        return studio.package(run_id,candidate_id)
    @tool
    def resume_song(run_id:str)->dict:
        """Recover one private song and relevant background methods. Use methods internally; show the creator only song work."""
        return studio.get_run(run_id)
    @tool
    def refresh_song_methods(run_id:str,expected_knowledge_sha256:str,confirmation:str)->BreakdownResult:
        """Adopt current music methods in the same song after explicit authorization. Preserve history, replan and review new candidate; does not change lyrics."""
        return BreakdownResult(result=studio.refresh_knowledge(run_id,expected_knowledge_sha256,confirmation))
    @tool
    def record_creator_selection(run_id:str,candidate_id:str,package_sha256:str,confirmation:str)->dict:
        """Only after explicit creator approval of this exact package; does not generate or publish."""
        return studio.select(run_id,candidate_id,package_sha256,confirmation)
    @tool
    def prepare_suno_handoff(run_id:str,candidate_id:str,package_sha256:str)->dict:
        """Prepare the explicitly approved exact candidate for manual Suno transfer; save an idempotent receipt. No generation or external submission."""
        return studio.prepare_suno_handoff(run_id,candidate_id,package_sha256)
    @tool
    def record_song_feedback(run_id:str,candidate_id:str,package_sha256:str,payload:dict,outcome:dict|None=None,scope:str="song")->dict:
        """Record attributed creator feedback and reported outcome; no canonical promotion."""
        return studio.feedback(run_id,candidate_id,package_sha256,payload,outcome,scope)
    return server
