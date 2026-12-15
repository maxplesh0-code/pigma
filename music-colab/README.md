# Make songs in your browser

## Option 1: Free website, zero setup
- ACE-Step: https://acemusic.ai
- HeartMuLa: https://heartmula.com

## Option 2: Your own copy on Google Colab (free GPU)
Click to open:

https://colab.research.google.com/github/maxplesh0-code/pigma/blob/claude/vibrant-rubin-uxmitd/music-colab/ACE_Step_1_5_Colab.ipynb

1. Sign in with Google
2. Runtime > Change runtime type > T4 GPU
3. Runtime > Run all
4. Open the `gradio.live` link it prints

Repo must be public for the link to work. If private: download the `.ipynb`, then in Colab use File > Upload notebook.

Link lasts while the Colab tab runs (free tier: a few hours).

## Option 3: Hugging Face Space (always-on link)
Duplicate the official ACE-Step Space on huggingface.co, pick a GPU (paid, about $0.40/hr on T4). Sleeps when idle.

## Why not Vercel
These models need a GPU. Vercel has no GPU. The older `yue-app` folder works around that by calling fal.ai (paid API key).
