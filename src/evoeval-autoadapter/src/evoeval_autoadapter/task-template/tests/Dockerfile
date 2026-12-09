# Verifier image: the original's evaluation image (evoeval 0.1.0, evalplus 0.2.0, numpy 1.26.4,
# Python 3.9.17), pinned by digest. Harbor runs it as a separate container that receives only
# /workspace/solution.py from the agent.
FROM evoeval/evoeval@sha256:47479ef7f0cc830659c99cae75cd03ba898773ca4643d54f27995bbd8d25dc7c
# The image's entry point runs the evaluator CLI; the verifier container needs a shell instead.
ENTRYPOINT []
CMD ["sleep", "infinity"]
# The other files of this folder (test.sh, evaluate_task.py, agent_answer.py, problem.json),
# packed by the adapter as a gzip tar in base64, so that the image builds without a build
# context. List them with: echo '<data>' | base64 -d | tar -tzv
RUN mkdir -p /tests && echo '{tests_tar_b64}' | base64 -d | tar -xzf - -C /tests
WORKDIR /tests
