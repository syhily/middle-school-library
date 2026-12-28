FROM python:3.8-slim
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==1.7.1+cpu torchvision==0.8.2+cpu -f https://download.pytorch.org/whl/torch_stable.html
RUN pip install --no-cache-dir dgl==0.6.1 numpy==1.23.5 yacs==0.1.8 cython==0.29.36 tqdm==4.66.1 pandas==1.3.5 imagehash==4.3.1 antlr4-python3-runtime==4.9.3 kanren==0.2.3 sympy==1.9 scipy==1.10.0 opencv-python-headless==4.9.0.80 scikit-image==0.19.3 scikit-learn==1.0.2 matplotlib==3.3.4 pycocotools==2.0.7 pillow==9.5.0
WORKDIR /work
