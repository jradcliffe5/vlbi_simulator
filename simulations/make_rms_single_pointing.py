import numpy as np
import os, ast, sys
import casatools
from casatasks import *
from simulator_functions import *
try:
	from astropy.io import fits
except:
	import pyfits as fits
casalog.showconsole(True)

try:
	i = sys.argv.index("-c") + 2
except:
	i = 1
	pass

inputs = headless(sys.argv[i])
inputs['clean_rms'] = 'True'

## get images
pbs = []
ims = []
cims = []
for i in os.listdir('%s'%inputs['output_path']):
	if i.endswith('.ms.pb'):
		pbs.append("%s/%s"%(inputs['output_path'],i))
	elif i.endswith('.ms_pb.image'):
		ims.append("%s/%s"%(inputs['output_path'],i))
	elif i.endswith('.ms.image'):
		cims.append("%s/%s"%(inputs['output_path'],i))
ims.sort()
pbs.sort()
cims.sort()

if inputs['clean_rms'] == 'True':
	for i in range(len(cims)):
		rms = imstat(imagename=cims[i])['rms'].squeeze()
		os.system('rm -r %s.rg'%cims[i])
		immath(imagename=pbs[i],outfile=cims[i]+'.rg',expr='%.9f/IM0'%rms)
		os.system('rm -r %s.rg.fits'%cims[i])
		exportfits(imagename=cims[i]+'.rg',fitsimage=cims[i]+'.rg.fits',overwrite=True)
		header = fits.open(cims[i]+'.rg.fits')[0].header
		temp_array = fits.open(cims[i]+'.rg.fits')[0].data.squeeze()
		output_data = 1/np.sqrt(np.nansum((1/(temp_array*temp_array)),axis=2))
		header.close()
		temp_array.close()
		hdu = fits.open('%s.rg.fits'%(cims[i]))
		hdu[0].data[0,0,:,:] = output_data
		hdu.writeto('%s.rms.fits'%(cims[i]))
		hdu.close()
else:
	pass
