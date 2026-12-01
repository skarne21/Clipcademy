"""Evaluate source-quote checks against teacher verdicts and deliberately planted source errors.

The runner measures deterministic quote/source matching. It does not judge factual correctness; the
golden set must contain real teacher verdicts from the pilot lecture and cannot be synthesized here.
"""
import argparse
import json
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'learning'))
SEEDED_ERROR_SET_VERSION = 'biology-L19-L22-seeded-v2'


def _normalized(text):
    return ' '.join(str(text).replace('’', "'").replace('‘', "'")
                    .replace('“', '"').replace('”', '"').split())


def source_check(source, excerpt):
    """Return true only when a normalized excerpt appears verbatim in its source."""
    source, excerpt = _normalized(source), _normalized(excerpt)
    return bool(excerpt) and excerpt in source


def seeded_errors():
    """Twenty one-fault biology cases grounded in the four supplied lecture-note PDFs."""
    seeds = [
        (19, 1, 'claim', 'growth direction reversed',
         'DNA synthesis occurs only in the 5′ to 3′ direction, meaning new bases are being added to the 3′ end of an existing strand.',
         'DNA synthesis occurs only in the 3′ to 5′ direction, adding new bases to the 5′ end.',
         'New DNA grows from the 3′ end toward the 5′ end.'),
        (19, 1, 'claim', 'polymerase initiation error',
         "DNA polymerase can only add new bases to the 3′ end of an existing complementary strand. It can't synthesize a complementary strand of DNA from scratch.",
         'DNA polymerase can synthesize a complementary strand of DNA from scratch.',
         'DNA polymerase starts the new strand without a primer.'),
        (19, 1, 'feedback', 'wrong ligase function',
         'DNA ligase closes this gap in the sugar phosphate backbone without adding new bases to the 3′ of the growing strand.',
         'DNA ligase closes this gap by adding new bases to the 3′ end of the growing strand.',
         'Ligase adds the missing nucleotides to extend the strand.'),
        (19, 2, 'claim', 'primase and polymerase swapped',
         'Unlike DNA polymerase, primase can start synthesis from scratch on a single stranded template strand.',
         'DNA polymerase can start synthesis from scratch on a single stranded template strand.',
         'DNA polymerase starts the primer on the bare template.'),
        (19, 2, 'question', 'leading strand direction reversed',
         'The strand that is synthesized toward the replication fork is called the leading strand.',
         'The strand that is synthesized away from the replication fork is called the leading strand.',
         'Which strand is synthesized away from the fork? Expected answer: the leading strand.'),
        (20, 1, 'claim', 'proofreading timing reversed',
         'DNA polymerase has exonuclease activity. If it adds the wrong base, exonuclease will back up and remove the incorrect base from the 3′ end.',
         'Proofreading by DNA polymerase occurs only after replication is complete.',
         'Mismatch repair is the immediate exonuclease correction during base addition.'),
        (20, 1, 'claim', 'exonuclease action reversed',
         'Exonuclease is an enzyme that can remove a nucleotide from the end of a nucleic acid strand.',
         'Exonuclease is an enzyme that adds a nucleotide to the end of a nucleic acid strand.',
         'Exonuclease adds a correct nucleotide onto the end of the strand.'),
        (20, 1, 'claim', 'UV target bases changed',
         'When UV light hits DNA, it causes adjacent C’s and T’s to form covalent bonds with each other.',
         'When UV light hits DNA, it causes adjacent A’s and G’s to form covalent bonds with each other.',
         'UV damage joins neighboring adenine and guanine bases.'),
        (20, 1, 'feedback', 'UV repair leaves lesion',
         'To correct UV damage, enzymes recognize the site, remove bases on the damaged strand, replace them, and reconnect the backbone.',
         'UV repair leaves the damaged bases in place and copies through the bulge normally.',
         'The repair process keeps the linked bases and ignores the bulge.'),
        (20, 1, 'question', 'wrong enzyme assigned UV repair',
         'To correct this damage, enzymes and proteins break the backbone, remove the bases on the damaged strand, replace them, and rejoin the DNA.',
         'DNA ligase recognizes and removes the UV-linked bases from the damaged strand.',
         'Which enzyme alone recognizes and excises the UV lesion? Expected answer: DNA ligase.'),
        (21, 1, 'claim', 'template and coding strands swapped',
         'The strand read by RNA polymerase is the template strand; the complementary non-template (coding) strand is not transcribed.',
         'The non-template coding strand is read and transcribed by RNA polymerase.',
         'RNA polymerase reads the coding strand and leaves the template strand alone.'),
        (21, 1, 'claim', 'promoter and terminator swapped',
         'Promoter - a region of the gene where RNA polymerase makes initial contact with DNA to start transcription.',
         'The promoter is where RNA polymerase stops transcription and releases the RNA.',
         'The promoter marks the end of transcription.'),
        (21, 1, 'claim', 'wrong polymerase substrate',
         'NTPs enter a channel in the enzyme. A matching NTP supports formation of a phosphodiester bond during RNA synthesis.',
         'RNA polymerase uses deoxyribonucleotides to make the RNA strand.',
         'RNA polymerase builds RNA from deoxyribonucleotides.'),
        (21, 1, 'claim', 'codons moved to transcription',
         'Codons are only in translation.',
         'Codons are read during transcription as RNA polymerase copies the DNA template.',
         'Codons are part of transcription, not translation.'),
        (21, 1, 'question', 'NTP matching rule removed',
         'If one of the NTPs matches the next base in the template DNA, the enzyme catalyzes formation of a phosphodiester bond.',
         'Any NTP triggers a phosphodiester bond, whether or not it matches the template base.',
         'Does the incoming NTP need to match the next template base? Expected answer: no.'),
        (22, 1, 'claim', 'codon and anticodon location swapped',
         'The anticodon is a sequence of three bases that is complementary to a codon in an mRNA.',
         'The anticodon is a three-base sequence on mRNA that pairs with a tRNA codon.',
         'The mRNA carries the anticodon and the tRNA carries the codon.'),
        (22, 1, 'question', 'start codon pairing changed',
         'The AUG start codon pairs with a tRNA anticodon UAC and carries methionine.',
         'The AUG start codon pairs with a tRNA anticodon UAA and carries methionine.',
         'Which anticodon pairs with AUG? Expected answer: UAA.'),
        (22, 1, 'claim', 'A and P site roles swapped',
         'A - where amino acid charged tRNAs enter. P - the site where peptide bond formation takes place.',
         'Charged tRNAs enter at the P site, and the peptide bond forms at the A site.',
         'The P site is where charged tRNAs enter; the A site makes the peptide bond.'),
        (22, 2, 'claim', 'E site role reversed',
         'The now uncharged tRNA exits the ribosome from the E site.',
         'The E site is where a charged tRNA first enters the ribosome.',
         'Charged tRNAs enter through the E site.'),
        (22, 1, 'claim', 'tRNA cargo changed',
         'tRNAs carry an amino acid to the correct codon in mRNA.',
         'tRNAs carry a nucleotide to the correct codon in mRNA.',
         'Each tRNA carries the next nucleotide to the mRNA.'),
    ]
    return [{'case_id': f'seeded-L{lecture}-{n:02d}', 'lecture': lecture, 'page': page,
             'item_type': item_type, 'planted_error': error, 'candidate_text': candidate,
             'source': source, 'excerpt': bad}
            for n, (lecture, page, item_type, error, source, bad, candidate) in enumerate(seeds, 1)]


def evaluate(dataset, model_id='source-check-exact-v1', prompt_version='source-check-v1',
             store=None, release_id=None, commit_sha=None, build_id=None):
    if not isinstance(dataset, dict):
        raise ValueError('evaluation dataset must be a JSON object')
    golden = dataset.get('golden')
    seeds = dataset.get('seeded_errors') or seeded_errors()
    if not isinstance(golden, list) or not 30 <= len(golden) <= 50:
        raise ValueError('evaluation requires 30–50 teacher-verdict cases in golden')
    if not isinstance(seeds, list) or len(seeds) < 20:
        raise ValueError('evaluation requires at least 20 seeded-error cases')
    ids = [item.get('case_id') for item in golden + seeds if isinstance(item, dict)]
    if len(ids) != len(golden) + len(seeds) or any(not isinstance(i, str) or not i for i in ids) \
            or len(set(ids)) != len(ids):
        raise ValueError('evaluation case IDs must be non-empty and unique')
    disagreements = []
    for item in golden:
        verdict = item.get('teacher_verdict')
        if verdict not in ('supported', 'unsupported') or not isinstance(item.get('source'), str) \
                or not isinstance(item.get('excerpt'), str):
            raise ValueError('golden cases need source, excerpt and an actual teacher_verdict')
        predicted = source_check(item['source'], item['excerpt'])
        if predicted != (verdict == 'supported'):
            disagreements.append(item['case_id'])
    golden_pass_rate = (len(golden) - len(disagreements)) / len(golden)
    caught = sum(not source_check(item['source'], item['excerpt']) for item in seeds)
    seeded_error_catch_rate = caught / len(seeds)
    previous = store.latest_eval_run() if store else None
    same_eval_set = previous and previous['eval_set_version'] == str(dataset.get('eval_set_version') or 'unversioned')
    no_golden_regression = not same_eval_set or golden_pass_rate >= previous['golden_pass_rate']
    result = {'eval_run_id': str(uuid.uuid4()), 'eval_set_version': str(dataset.get('eval_set_version') or 'unversioned'),
              'model_id': model_id, 'prompt_version': prompt_version,
              'seeded_error_set_version': SEEDED_ERROR_SET_VERSION,
              'golden_cases': len(golden), 'seeded_error_cases': len(seeds),
              'golden_pass_rate': golden_pass_rate, 'seeded_error_catch_rate': seeded_error_catch_rate,
              'golden_disagreements': disagreements, 'seeded_errors_caught': caught,
              'no_golden_regression': no_golden_regression,
              'release_gate_pass': seeded_error_catch_rate >= 0.8 and no_golden_regression}
    if store:
        store.record_eval_run(result['eval_run_id'], model_id, prompt_version, result['eval_set_version'], result)
        if release_id:
            store.record_release_eval(release_id, model_id, prompt_version, result['eval_run_id'], result,
                                      commit_sha=commit_sha, build_id=build_id)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path, help='JSON with 30–50 teacher-verdict golden cases')
    parser.add_argument('--db', type=Path, required=True, help='course SQLite database for durable eval records')
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--prompt-version', required=True)
    parser.add_argument('--release-id')
    parser.add_argument('--commit-sha')
    parser.add_argument('--build-id')
    args = parser.parse_args(argv)
    from courses import CourseStore
    store = CourseStore(args.db)
    try:
        result = evaluate(json.loads(args.dataset.read_text(encoding='utf-8')), args.model_id,
                          args.prompt_version, store, args.release_id, args.commit_sha, args.build_id)
    finally:
        store.db.close()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
